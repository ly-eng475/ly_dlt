"""企业级全台账后台 CRUD、手工工单状态机流转及 CSV/Excel 批量导入导出路由。"""

from __future__ import annotations

import csv
import io
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import StreamingResponse
from openpyxl import Workbook, load_workbook
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.security import get_current_user, require_roles
from app.db.models import AuditLog, Building, Lead, ServiceTicket, Tenant, Unit, User
from app.db.session import get_db
from app.mcp_server.security_gate import ALLOWED_TICKET_TRANSITIONS

router = APIRouter(prefix="/api/v1", tags=["企业后台台账管理与导入导出"])


class UnitUpdate(BaseModel):
    area_sqm: float | None = Field(default=None, gt=0)
    floor_height_m: float | None = Field(default=None, gt=0)
    load_kn: float | None = Field(default=None, gt=0)
    list_rent_per_sqm: float | None = Field(default=None, gt=0)
    floor_rent_per_sqm: float | None = Field(default=None, gt=0)
    status: Literal["available", "leased", "reserved", "maintenance"] | None = None
    vacant_days: int | None = Field(default=None, ge=0)
    tags: list[str] | None = None


class LeadUpdate(BaseModel):
    company_name: str | None = None
    industry: str | None = None
    contact_name: str | None = None
    contact_phone: str | None = None
    required_area_sqm: float | None = Field(default=None, gt=0)
    budget_per_sqm: float | None = Field(default=None, gt=0)
    desired_lease_months: int | None = Field(default=None, ge=12, le=120)
    status: str | None = None
    special_requirements: str | None = None


class TenantCreate(BaseModel):
    company_name: str = Field(min_length=2, max_length=128)
    industry: str = Field(min_length=1, max_length=64)
    unit_id: int
    contact_name: str = Field(min_length=1, max_length=64)
    contact_phone: str = Field(min_length=4, max_length=32)
    enterprise_tier: str = Field(default="成长型科技企业", max_length=32)
    headcount: int = Field(default=30, ge=1)
    annual_revenue_wan: float = Field(default=2000.0, ge=0)
    tax_contribution_wan: float = Field(default=120.0, ge=0)
    lease_start_date: date
    lease_end_date: date
    monthly_rent: float = Field(gt=0)
    property_fee_monthly: float = Field(default=4000.0, ge=0)
    qualifications: list[str] = Field(default_factory=list)


class TenantUpdate(BaseModel):
    company_name: str | None = None
    industry: str | None = None
    contact_name: str | None = None
    contact_phone: str | None = None
    headcount: int | None = Field(default=None, ge=1)
    annual_revenue_wan: float | None = Field(default=None, ge=0)
    monthly_rent: float | None = Field(default=None, gt=0)
    lease_end_date: date | None = None
    expansion_signal: bool | None = None
    expansion_note: str | None = None
    status: str | None = None


class TicketCreate(BaseModel):
    ticket_type: Literal["policy_application", "enterprise_request", "repair_request"]
    company_name: str = Field(min_length=1, max_length=128)
    unit_code: str = Field(min_length=2, max_length=32)
    category: str = Field(default="综合企服", max_length=64)
    title: str = Field(min_length=2, max_length=200)
    description: str = Field(min_length=2, max_length=2000)
    priority: Literal["low", "medium", "high", "urgent"] = "medium"


class TicketTransitionRequest(BaseModel):
    target_status: Literal["assigned", "in_progress", "resolved", "closed", "cancelled"]
    assignee_name: str | None = None
    assignee_group: str | None = None
    note: str = ""


def _record_admin_audit(
    db: Session,
    *,
    action_type: str,
    operator_username: str,
    target_ref: str,
    reason: str,
    risk_level: str = "L1",
) -> None:
    db.add(
        AuditLog(
            thread_id="admin-console",
            action_type=action_type,
            risk_level=risk_level,
            tool_name="admin_crud",
            operator_username=operator_username,
            approver_username=operator_username,
            decision="approve",
            reason=reason,
            target_ref=target_ref,
            execution_status="completed",
        )
    )


# ==================== 空间单元 CRUD ====================


@router.patch("/units/{unit_id}", summary="更新空间单元参数或出租状态")
def update_unit(
    unit_id: int,
    payload: UnitUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("park_admin", "leasing_manager")),
) -> dict[str, Any]:
    unit = db.get(Unit, unit_id)
    if unit is None:
        raise HTTPException(status_code=404, detail="空间单元不存在")
    updates = payload.model_dump(exclude_unset=True)
    for k, v in updates.items():
        if v is not None:
            setattr(unit, k, v)
    if unit.status == "leased":
        unit.vacant_days = 0
    _record_admin_audit(
        db,
        action_type="update_unit",
        operator_username=current_user.username,
        target_ref=unit.unit_code,
        reason=f"更新空间单元字段：{list(updates.keys())}",
    )
    db.commit()
    db.refresh(unit)
    return {"id": unit.id, "unit_code": unit.unit_code, "status": unit.status, "list_rent_per_sqm": unit.list_rent_per_sqm}


@router.delete("/units/{unit_id}", summary="删除未出租的空间单元")
def delete_unit(
    unit_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("park_admin")),
) -> dict[str, Any]:
    unit = db.get(Unit, unit_id)
    if unit is None:
        raise HTTPException(status_code=404, detail="空间单元不存在")
    if unit.status == "leased" or db.scalar(select(Tenant).where(Tenant.unit_id == unit.id)) is not None:
        raise HTTPException(status_code=409, detail="该单元当前绑定在园企业，禁止删除")
    code = unit.unit_code
    db.delete(unit)
    _record_admin_audit(
        db,
        action_type="delete_unit",
        operator_username=current_user.username,
        target_ref=code,
        reason=f"删除空置空间单元 {code}",
        risk_level="L2",
    )
    db.commit()
    return {"deleted": True, "unit_code": code}


# ==================== 招商线索 CRUD ====================


@router.patch("/leads/{lead_id}", summary="更新企业招商需求线索")
def update_lead(
    lead_id: int,
    payload: LeadUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("park_admin", "leasing_manager")),
) -> dict[str, Any]:
    lead = db.get(Lead, lead_id)
    if lead is None:
        raise HTTPException(status_code=404, detail="招商线索不存在")
    updates = payload.model_dump(exclude_unset=True)
    for k, v in updates.items():
        if v is not None:
            setattr(lead, k, v)
    _record_admin_audit(
        db,
        action_type="update_lead",
        operator_username=current_user.username,
        target_ref=lead.company_name,
        reason=f"更新招商线索：{list(updates.keys())}",
    )
    db.commit()
    db.refresh(lead)
    return {"id": lead.id, "company_name": lead.company_name, "status": lead.status}


@router.delete("/leads/{lead_id}", summary="删除企业招商线索")
def delete_lead(
    lead_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("park_admin", "leasing_manager")),
) -> dict[str, Any]:
    lead = db.get(Lead, lead_id)
    if lead is None:
        raise HTTPException(status_code=404, detail="招商线索不存在")
    name = lead.company_name
    db.delete(lead)
    _record_admin_audit(
        db,
        action_type="delete_lead",
        operator_username=current_user.username,
        target_ref=name,
        reason=f"删除招商需求线索 {name}",
    )
    db.commit()
    return {"deleted": True, "company_name": name}


# ==================== 在园企业档案 CRUD ====================


@router.post("/tenants", status_code=status.HTTP_201_CREATED, summary="新增在园企业入驻档案")
def create_tenant(
    payload: TenantCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("park_admin", "leasing_manager")),
) -> dict[str, Any]:
    unit = db.get(Unit, payload.unit_id)
    if unit is None:
        raise HTTPException(status_code=404, detail="绑定的空间单元不存在")
    if db.scalar(select(Tenant).where(Tenant.unit_id == unit.id)) is not None:
        raise HTTPException(status_code=409, detail=f"空间单元 {unit.unit_code} 已被其他企业承租")

    tenant = Tenant(
        company_name=payload.company_name.strip(),
        industry=payload.industry.strip(),
        unit_id=unit.id,
        contact_name=payload.contact_name.strip(),
        contact_phone=payload.contact_phone.strip(),
        enterprise_tier=payload.enterprise_tier.strip(),
        headcount=payload.headcount,
        annual_revenue_wan=payload.annual_revenue_wan,
        tax_contribution_wan=payload.tax_contribution_wan,
        lease_start_date=payload.lease_start_date,
        lease_end_date=payload.lease_end_date,
        monthly_rent=payload.monthly_rent,
        property_fee_monthly=payload.property_fee_monthly,
        qualifications=payload.qualifications,
        property_service_scope=["中央空调主机与风机盘管", "公区及入户强弱电线路", "消防喷淋与给排水主管道"],
        property_service_excluded=["企业自购办公电脑/服务器", "企业定制实验仪器设备"],
        status="active",
    )
    unit.status = "leased"
    unit.vacant_days = 0
    db.add(tenant)
    _record_admin_audit(
        db,
        action_type="create_tenant",
        operator_username=current_user.username,
        target_ref=f"{tenant.company_name}({unit.unit_code})",
        reason=f"企业正式入驻建档，绑定单元 {unit.unit_code}",
    )
    db.commit()
    db.refresh(tenant)
    return {"id": tenant.id, "company_name": tenant.company_name, "unit_code": unit.unit_code}


@router.patch("/tenants/{tenant_id}", summary="更新在园企业档案信息")
def update_tenant(
    tenant_id: int,
    payload: TenantUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("park_admin", "leasing_manager", "ops_dispatcher")),
) -> dict[str, Any]:
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="在园企业档案不存在")
    updates = payload.model_dump(exclude_unset=True)
    for k, v in updates.items():
        if v is not None:
            setattr(tenant, k, v)
    _record_admin_audit(
        db,
        action_type="update_tenant",
        operator_username=current_user.username,
        target_ref=tenant.company_name,
        reason=f"更新企业档案：{list(updates.keys())}",
    )
    db.commit()
    db.refresh(tenant)
    return {"id": tenant.id, "company_name": tenant.company_name, "status": tenant.status}


# ==================== 统一工单后台建单与状态机流转 ====================


@router.post("/tickets", status_code=status.HTTP_201_CREATED, summary="后台手工新建统一企业服务工单")
def create_service_ticket_manual(
    payload: TicketCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    enterprise_id = current_user.tenant_id
    company_name = payload.company_name.strip()
    unit_code = payload.unit_code.strip().upper()

    if current_user.role == "tenant_user":
        my_tenant = db.scalar(
            select(Tenant)
            .options(selectinload(Tenant.unit))
            .where(Tenant.id == current_user.tenant_id)
        )
        if my_tenant is None:
            raise HTTPException(status_code=403, detail="当前租户未绑定在园企业档案")
        if unit_code != my_tenant.unit.unit_code:
            raise HTTPException(
                status_code=403,
                detail=f"受限租户仅可为本企业承租单元（{my_tenant.unit.unit_code}）提交工单",
            )
        enterprise_id = my_tenant.id
        company_name = my_tenant.company_name
    else:
        matched_t = db.scalar(
            select(Tenant).join(Unit).where(Unit.unit_code == unit_code)
        )
        if matched_t is not None:
            enterprise_id = matched_t.id

    ticket_no = f"TK-{date.today().year}-{uuid.uuid4().hex[:4].upper()}"
    sla_hours = 4 if payload.priority in ("high", "urgent") else 24
    tk = ServiceTicket(
        ticket_no=ticket_no,
        ticket_type=payload.ticket_type,
        enterprise_id=enterprise_id,
        company_name=company_name,
        unit_code=unit_code,
        category=payload.category.strip(),
        title=payload.title.strip(),
        description=payload.description.strip(),
        priority=payload.priority,
        status="open",
        assignee_name="",
        assignee_group="暖通工程组" if payload.ticket_type == "repair_request" else "企业服务组",
        sla_hours=sla_hours,
        due_at=datetime.now(timezone.utc) + timedelta(hours=sla_hours),
        verified_in_scope=True,
        verification_note="后台手工建单已完成企业与单元核验",
        created_by=current_user.username,
    )
    db.add(tk)
    _record_admin_audit(
        db,
        action_type="manual_create_ticket",
        operator_username=current_user.username,
        target_ref=ticket_no,
        reason=f"后台创建 {payload.ticket_type} 工单：{payload.title}",
    )
    db.commit()
    db.refresh(tk)
    return {"id": tk.id, "ticket_no": tk.ticket_no, "status": tk.status}


@router.post("/tickets/{ticket_id}/transition", summary="后台按状态机手工派单、流转状态或关单")
def transition_ticket_manual(
    ticket_id: int,
    payload: TicketTransitionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("park_admin", "ops_dispatcher")),
) -> dict[str, Any]:
    tk = db.get(ServiceTicket, ticket_id)
    if tk is None:
        raise HTTPException(status_code=404, detail="工单不存在")

    allowed = ALLOWED_TICKET_TRANSITIONS.get(tk.status, set())
    if payload.target_status not in allowed:
        raise HTTPException(
            status_code=409,
            detail=f"非法状态流转：工单当前为 {tk.status}，不允许直接流转至 {payload.target_status}（合法目标：{sorted(allowed)}）",
        )

    old_status = tk.status
    tk.status = payload.target_status
    if payload.target_status == "assigned":
        if not (payload.assignee_name and payload.assignee_name.strip()):
            raise HTTPException(status_code=422, detail="派单时必须指定承接人员（assignee_name）")
        tk.assignee_name = payload.assignee_name.strip()
        if payload.assignee_group:
            tk.assignee_group = payload.assignee_group.strip()
        tk.assigned_by = current_user.username
    elif payload.target_status in ("resolved", "closed"):
        if payload.note.strip():
            tk.resolution_summary = payload.note.strip()
        if payload.target_status == "closed":
            tk.closed_by = current_user.username

    _record_admin_audit(
        db,
        action_type=f"manual_ticket_{payload.target_status}",
        operator_username=current_user.username,
        target_ref=tk.ticket_no,
        reason=f"工单 {tk.ticket_no} 状态从 {old_status} 流转至 {payload.target_status}：{payload.note or tk.assignee_name}",
        risk_level="L2" if payload.target_status in ("assigned", "closed") else "L1",
    )
    db.commit()
    db.refresh(tk)
    return {
        "id": tk.id,
        "ticket_no": tk.ticket_no,
        "old_status": old_status,
        "status": tk.status,
        "assignee_name": tk.assignee_name,
    }


# ==================== CSV / Excel 批量导入与报表导出 ====================


def _stream_xlsx(filename: str, headers: list[str], rows: list[list[Any]]) -> StreamingResponse:
    wb = Workbook()
    ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _stream_csv(filename: str, headers: list[str], rows: list[list[Any]]) -> StreamingResponse:
    buf = io.StringIO()
    buf.write("\ufeff")  # UTF-8 BOM，避免 Windows Excel 打开中文乱码
    writer = csv.writer(buf)
    writer.writerow(headers)
    writer.writerows(rows)
    return StreamingResponse(
        io.BytesIO(buf.getvalue().encode("utf-8")),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/export/{resource}", summary="导出空间单元 / 在园企业 / 统一工单 Excel 或 CSV 报表")
def export_resource(
    resource: Literal["units", "tenants", "tickets"],
    fmt: Literal["xlsx", "csv"] = Query(default="xlsx", alias="format"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> StreamingResponse:
    is_tenant = current_user.role == "tenant_user"
    today_tag = date.today().strftime("%Y%m%d")

    if resource == "units":
        units = db.scalars(select(Unit).options(selectinload(Unit.building)).order_by(Unit.unit_code.asc())).all()
        headers = ["单元编号", "楼宇编号", "楼宇名称", "楼层", "面积(㎡)", "层高(m)", "承重(kN)", "挂牌单价", "状态", "空置天数"]
        if not is_tenant:
            headers.insert(8, "内部底价")
        rows: list[list[Any]] = []
        for u in units:
            row: list[Any] = [
                u.unit_code, u.building.code, u.building.name, u.floor, u.area_sqm,
                u.floor_height_m, u.load_kn, u.list_rent_per_sqm, u.status, u.vacant_days,
            ]
            if not is_tenant:
                row.insert(8, u.floor_rent_per_sqm)
            rows.append(row)
        fn = f"parkops_units_{today_tag}.{fmt}"
        return _stream_xlsx(fn, headers, rows) if fmt == "xlsx" else _stream_csv(fn, headers, rows)

    if resource == "tenants":
        stmt = select(Tenant).options(selectinload(Tenant.unit).selectinload(Unit.building)).order_by(Tenant.id.asc())
        if is_tenant:
            stmt = stmt.where(Tenant.id == current_user.tenant_id)
        tenants = db.scalars(stmt).all()
        headers = ["企业名称", "所属行业", "承租单元", "所在楼宇", "联系人", "联系电话", "团队人数", "年营收(万元)", "月租金(元)", "租期起", "租期止", "状态"]
        rows = [
            [
                t.company_name, t.industry, t.unit.unit_code, t.unit.building.name,
                t.contact_name, t.contact_phone, t.headcount, t.annual_revenue_wan,
                t.monthly_rent, str(t.lease_start_date), str(t.lease_end_date), t.status,
            ]
            for t in tenants
        ]
        fn = f"parkops_tenants_{today_tag}.{fmt}"
        return _stream_xlsx(fn, headers, rows) if fmt == "xlsx" else _stream_csv(fn, headers, rows)

    stmt_tk = select(ServiceTicket).order_by(ServiceTicket.id.desc())
    if is_tenant:
        stmt_tk = stmt_tk.where(ServiceTicket.enterprise_id == current_user.tenant_id)
    tickets = db.scalars(stmt_tk).all()
    headers = ["工单编号", "工单类型", "企业名称", "单元编号", "标题", "优先级", "状态", "处理人", "承接班组", "SLA(小时)", "创建时间"]
    rows = [
        [
            tk.ticket_no, tk.ticket_type, tk.company_name, tk.unit_code, tk.title,
            tk.priority, tk.status, tk.assignee_name, tk.assignee_group, tk.sla_hours,
            tk.created_at.isoformat() if tk.created_at else "",
        ]
        for tk in tickets
    ]
    fn = f"parkops_tickets_{today_tag}.{fmt}"
    return _stream_xlsx(fn, headers, rows) if fmt == "xlsx" else _stream_csv(fn, headers, rows)


@router.get("/import/template/{resource}", summary="下载空间单元或招商线索标准 Excel 导入模板")
def download_import_template(
    resource: Literal["units", "leads"],
    _: User = Depends(require_roles("park_admin", "leasing_manager")),
) -> StreamingResponse:
    if resource == "units":
        headers = ["building_code", "unit_code", "floor", "area_sqm", "floor_height_m", "load_kn", "list_rent_per_sqm", "floor_rent_per_sqm", "vacant_days", "tags"]
        sample = [["A1", "A1-1208", 12, 520, 4.2, 4.5, 92, 82, 35, "精装研发,南北通透"]]
        return _stream_xlsx("parkops_units_template.xlsx", headers, sample)
    headers = ["company_name", "industry", "contact_name", "contact_phone", "required_area_sqm", "budget_per_sqm", "desired_lease_months", "headcount", "expected_move_in_date", "special_requirements"]
    sample = [["极光智算科技", "人工智能", "周经理", "13800138099", 550, 90, 36, 48, str(date.today() + timedelta(days=45)), "需独立机房与光纤专线"]]
    return _stream_xlsx("parkops_leads_template.xlsx", headers, sample)


def _read_tabular_rows(filename: str, raw_bytes: bytes) -> list[dict[str, Any]]:
    lower = (filename or "").lower()
    if lower.endswith(".xlsx"):
        wb = load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
        ws = wb.active
        all_rows = list(ws.iter_rows(values_only=True))
        if len(all_rows) < 2:
            return []
        headers = [str(h or "").strip() for h in all_rows[0]]
        result: list[dict[str, Any]] = []
        for row in all_rows[1:]:
            if not any(v is not None and str(v).strip() for v in row):
                continue
            result.append({headers[i]: row[i] for i in range(min(len(headers), len(row)))})
        return result

    if lower.endswith(".csv"):
        for enc in ("utf-8-sig", "utf-8", "gb18030"):
            try:
                text = raw_bytes.decode(enc)
                reader = csv.DictReader(io.StringIO(text))
                return [dict(r) for r in reader if any((v or "").strip() for v in r.values())]
            except UnicodeDecodeError:
                continue
        raise HTTPException(status_code=400, detail="无法解码 CSV 文件，请使用 UTF-8 或 GBK 编码")

    raise HTTPException(status_code=400, detail="仅支持导入 .xlsx 或 .csv 文件")


@router.post("/import/{resource}", summary="批量导入空间单元或招商需求（.xlsx / .csv）")
async def import_resource(
    resource: Literal["units", "leads"],
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("park_admin", "leasing_manager")),
) -> dict[str, Any]:
    raw_bytes = await file.read()
    rows = _read_tabular_rows(file.filename or "import.xlsx", raw_bytes)
    if not rows:
        raise HTTPException(status_code=400, detail="导入文件为空或缺少有效数据行")

    imported = 0
    skipped = 0
    errors: list[str] = []

    if resource == "units":
        building_map = {b.code: b for b in db.scalars(select(Building)).all()}
        for idx, row in enumerate(rows, start=2):
            try:
                b_code = str(row.get("building_code") or "").strip().upper()
                u_code = str(row.get("unit_code") or "").strip().upper()
                b = building_map.get(b_code)
                if b is None or not u_code:
                    errors.append(f"第 {idx} 行：楼宇编码 {b_code} 不存在或单元号为空")
                    skipped += 1
                    continue
                if db.scalar(select(Unit).where(Unit.unit_code == u_code)) is not None:
                    errors.append(f"第 {idx} 行：空间编号 {u_code} 已存在，已跳过")
                    skipped += 1
                    continue
                tags_raw = str(row.get("tags") or "")
                tags = [t.strip() for t in tags_raw.replace("，", ",").split(",") if t.strip()]
                db.add(
                    Unit(
                        building_id=b.id,
                        unit_code=u_code,
                        floor=int(float(row.get("floor") or 1)),
                        area_sqm=float(row.get("area_sqm") or 300),
                        floor_height_m=float(row.get("floor_height_m") or b.standard_floor_height_m),
                        load_kn=float(row.get("load_kn") or b.floor_load_kn),
                        list_rent_per_sqm=float(row.get("list_rent_per_sqm") or 85),
                        floor_rent_per_sqm=float(row.get("floor_rent_per_sqm") or b.base_rent_floor),
                        status="available",
                        vacant_days=int(float(row.get("vacant_days") or 0)),
                        tags=tags,
                    )
                )
                imported += 1
            except Exception as exc:
                errors.append(f"第 {idx} 行解析异常：{exc}")
                skipped += 1
    else:
        for idx, row in enumerate(rows, start=2):
            try:
                cname = str(row.get("company_name") or "").strip()
                if not cname:
                    errors.append(f"第 {idx} 行：企业名称为空")
                    skipped += 1
                    continue
                exp_raw = str(row.get("expected_move_in_date") or "").strip()[:10]
                exp_date = date.fromisoformat(exp_raw) if exp_raw else (date.today() + timedelta(days=30))
                db.add(
                    Lead(
                        company_name=cname,
                        industry=str(row.get("industry") or "人工智能").strip(),
                        contact_name=str(row.get("contact_name") or "待补充").strip(),
                        contact_phone=str(row.get("contact_phone") or "13800000000").strip(),
                        required_area_sqm=float(row.get("required_area_sqm") or 400),
                        budget_per_sqm=float(row.get("budget_per_sqm") or 85),
                        desired_lease_months=int(float(row.get("desired_lease_months") or 36)),
                        headcount=int(float(row.get("headcount") or 30)),
                        expected_move_in_date=exp_date,
                        special_requirements=str(row.get("special_requirements") or "").strip(),
                        assigned_user_id=current_user.id,
                        status="new",
                    )
                )
                imported += 1
            except Exception as exc:
                errors.append(f"第 {idx} 行解析异常：{exc}")
                skipped += 1

    _record_admin_audit(
        db,
        action_type=f"batch_import_{resource}",
        operator_username=current_user.username,
        target_ref=file.filename or resource,
        reason=f"批量导入 {resource}：成功 {imported} 条，跳过 {skipped} 条",
    )
    db.commit()
    return {"resource": resource, "imported_count": imported, "skipped_count": skipped, "errors": errors[:20]}
