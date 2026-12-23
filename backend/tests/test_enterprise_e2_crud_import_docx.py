"""Stage E2 企业级后台 CRUD、工单状态机、CSV/Excel 批量导入导出与 Word (.docx) 政策解析测试。"""

from __future__ import annotations

import io
from datetime import date, timedelta

from docx import Document
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def _make_client() -> TestClient:
    settings = Settings(_env_file=None, llm_base_url="", llm_api_key="")
    app = create_app(
        settings,
        database_url="sqlite+pysqlite:///:memory:",
        use_in_memory_vector_store=True,
        enable_redis=False,
        use_memory_checkpointer=True,
    )
    return TestClient(app)


def _auth(client: TestClient, role: str) -> dict[str, str]:
    tok = client.post("/api/v1/auth/switch-role", json={"role": role}).json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


def test_docx_policy_upload_update_and_rag_sync() -> None:
    """上传 Word (.docx) 政策文档应自动提取标题与表格、建索引并支持停用同步过滤。"""
    doc = Document()
    doc.add_heading("第一章 量子计算专项资助", level=1)
    doc.add_paragraph("园区对量子计算与超导芯片研发企业给予首年 40% 研发办公租金补贴，单家上限 100 万元。")
    tbl = doc.add_table(rows=2, cols=2)
    tbl.rows[0].cells[0].text = "企业资质"
    tbl.rows[0].cells[1].text = "最高额度"
    tbl.rows[1].cells[0].text = "国家级专精特新"
    tbl.rows[1].cells[1].text = "100万元"
    buf = io.BytesIO()
    doc.save(buf)
    buf.seek(0)

    with _make_client() as client:
        h_admin = _auth(client, "park_admin")
        up = client.post(
            "/api/v1/policies/upload",
            headers=h_admin,
            data={
                "policy_code": "POL-2026-DOCX",
                "title": "量子计算研发办公租金补贴细则",
                "doc_type": "产业扶持政策",
                "category": "租金补贴",
                "visibility": "public",
                "applicable_industries": "量子计算,人工智能",
            },
            files={
                "file": (
                    "quantum_policy.docx",
                    buf.getvalue(),
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
        )
        assert up.status_code == 201
        pol = up.json()
        assert pol["parent_chunk_count"] >= 1
        assert "100万元" in pol["content"]

        # 立即检索命中该 docx 政策
        hit = client.post(
            "/api/v1/policies/search",
            headers=h_admin,
            json={"query": "量子计算超导芯片研发办公租金补贴"},
        ).json()
        assert hit["evidence_sufficient"] is True
        assert any(h["policy_code"] == "POL-2026-DOCX" for h in hit["hits"])

        # 在线设为废止后应立即从检索结果中过滤
        upd = client.patch(
            f"/api/v1/policies/{pol['id']}",
            headers=h_admin,
            json={"status": "expired"},
        )
        assert upd.status_code == 200 and upd.json()["status"] == "expired"
        hit_after = client.post(
            "/api/v1/policies/search",
            headers=h_admin,
            json={"query": "量子计算超导芯片研发办公租金补贴"},
        ).json()
        assert all(h["policy_code"] != "POL-2026-DOCX" for h in hit_after["hits"])


def test_crud_ticket_state_machine_and_excel_import_export() -> None:
    """验证空间/企业 CRUD、工单手工状态机防跳态、模板下载与 CSV/Excel 导入导出。"""
    with _make_client() as client:
        h_admin = _auth(client, "park_admin")
        h_dispatch = _auth(client, "ops_dispatcher")
        h_tenant = _auth(client, "tenant_user")

        # 1. 下载导入模板 + 批量导入 CSV 空间单元
        tpl = client.get("/api/v1/import/template/units", headers=h_admin)
        assert tpl.status_code == 200
        assert "spreadsheetml" in tpl.headers["content-type"]

        csv_body = (
            "building_code,unit_code,floor,area_sqm,floor_height_m,load_kn,list_rent_per_sqm,floor_rent_per_sqm,vacant_days,tags\n"
            "A1,A1-1501,15,520,4.2,4.5,95,85,40,精装研发\n"
            "A1,A1-1502,15,610,4.2,4.5,96,86,12,高区景观\n"
        ).encode("utf-8")
        imp = client.post(
            "/api/v1/import/units",
            headers=h_admin,
            files={"file": ("new_units.csv", csv_body, "text/csv")},
        )
        assert imp.status_code == 200
        assert imp.json()["imported_count"] == 2

        # 2. 更新新导入单元并绑定入驻企业档案
        units = client.get("/api/v1/units", headers=h_admin).json()
        u1501 = next(u for u in units if u["unit_code"] == "A1-1501")
        assert client.patch(f"/api/v1/units/{u1501['id']}", headers=h_admin, json={"list_rent_per_sqm": 93.0}).status_code == 200

        ten = client.post(
            "/api/v1/tenants",
            headers=h_admin,
            json={
                "company_name": "天枢量子科技有限公司",
                "industry": "人工智能",
                "unit_id": u1501["id"],
                "contact_name": "孙总",
                "contact_phone": "13900001111",
                "lease_start_date": str(date.today()),
                "lease_end_date": str(date.today() + timedelta(days=1095)),
                "monthly_rent": 48360.0,
            },
        )
        assert ten.status_code == 201
        # 已绑定企业的单元禁止删除
        assert client.delete(f"/api/v1/units/{u1501['id']}", headers=h_admin).status_code == 409

        # 3. 工单手工建单与严格状态机流转（open 不能直接 closed，必须逐级流转）
        tk = client.post(
            "/api/v1/tickets",
            headers=h_tenant,
            json={
                "ticket_type": "repair_request",
                "company_name": "星云智联科技有限公司",
                "unit_code": "B2-305",
                "category": "暖通空调",
                "title": "B2-305 会议室新风异响",
                "description": "会议室新风风口异响，请安排工程排查",
                "priority": "high",
            },
        )
        assert tk.status_code == 201
        tk_id = tk.json()["id"]

        # 越级直接关单应被 409 拦截
        assert (
            client.post(
                f"/api/v1/tickets/{tk_id}/transition",
                headers=h_dispatch,
                json={"target_status": "closed"},
            ).status_code
            == 409
        )
        # 合法状态机：open -> assigned -> in_progress -> resolved -> closed
        assert (
            client.post(
                f"/api/v1/tickets/{tk_id}/transition",
                headers=h_dispatch,
                json={"target_status": "assigned", "assignee_name": "张师傅"},
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"/api/v1/tickets/{tk_id}/transition",
                headers=h_dispatch,
                json={"target_status": "in_progress"},
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"/api/v1/tickets/{tk_id}/transition",
                headers=h_dispatch,
                json={"target_status": "resolved", "note": "已紧固新风风阀"},
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"/api/v1/tickets/{tk_id}/transition",
                headers=h_dispatch,
                json={"target_status": "closed", "note": "企业回访确认满意"},
            ).status_code
            == 200
        )

        # 4. Excel / CSV 报表导出校验（租户导出空间单元不含内部底价列）
        exp_xlsx = client.get("/api/v1/export/units?format=xlsx", headers=h_admin)
        assert exp_xlsx.status_code == 200 and len(exp_xlsx.content) > 200
        exp_csv_tenant = client.get("/api/v1/export/units?format=csv", headers=h_tenant)
        assert exp_csv_tenant.status_code == 200
        assert "内部底价" not in exp_csv_tenant.text
