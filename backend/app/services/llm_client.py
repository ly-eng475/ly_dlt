"""大模型推理客户端（支持 OpenAI 兼容外部 API 与内置本地确定性推理引擎）。"""

from __future__ import annotations

import logging
from datetime import date
from typing import Any

from openai import OpenAI
from sqlalchemy.orm import Session

from app.api.routes_park import get_effective_runtime_config
from app.core.config import Settings

logger = logging.getLogger(__name__)


class ParkLLMClient:
    """园区多 Agent 共享大模型客户端，支持按系统设置热切换外部 API 与内置本地引擎。"""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _call_external(
        self,
        db: Session | None,
        system_prompt: str,
        user_prompt: str,
        *,
        max_tokens: int = 1200,
    ) -> str | None:
        if db is not None:
            cfg = get_effective_runtime_config(self.settings, db)
            base_url = cfg["llm_base_url"]
            api_key = cfg["llm_api_key"]
            model = cfg["llm_model"]
        else:
            base_url = self.settings.llm_base_url.strip()
            api_key = self.settings.llm_api_key.strip()
            model = self.settings.llm_model.strip() or "deepseek-chat"

        if not (base_url and api_key):
            return None

        try:
            client = OpenAI(api_key=api_key, base_url=base_url, timeout=25.0)
            resp = client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.3,
                max_tokens=max_tokens,
            )
            content = resp.choices[0].message.content if resp.choices else None
            return content.strip() if content else None
        except Exception as exc:
            logger.warning("外部大模型 API 调用失败，已安全切换内置本地引擎生成: %s", exc)
            return None

    def generate_leasing_proposal(
        self,
        *,
        lead: dict[str, Any],
        selected_unit: dict[str, Any],
        policies: list[dict[str, Any]],
        subsidy: dict[str, Any],
        quote: dict[str, Any],
        compliance_note: str = "",
        db: Session | None = None,
    ) -> str:
        """生成结构化 Markdown 版《星河智谷产业园定制招商入驻方案书》。"""
        quals = "、".join(lead.get("qualifications") or []) or "一般成长型企业"
        policy_lines = []
        for idx, pol in enumerate(policies, start=1):
            snippet = str(pol.get("snippet", "")).replace("\n", " ").strip()[:160]
            policy_lines.append(
                f"{idx}. **{pol['title']}**（编号 `{pol['policy_code']}`，类别：{pol['category']}，"
                f"单家上限 {pol['max_subsidy_amount']:.0f} 万元）\n"
                f"   - 条款依据：「{snippet}」"
            )
        policy_section = "\n".join(policy_lines) if policy_lines else "暂未匹配到特定专项补贴政策，可按园区普惠企服清单提供全流程申报辅导。"

        subsidy_rows = []
        for item in subsidy.get("breakdown", []):
            subsidy_rows.append(
                f"| {item['policy_code']} | {item['title']} | {item['estimated_subsidy_wan']:.2f} 万元 | {item['formula']} |"
            )
        subsidy_table = (
            "\n".join(subsidy_rows)
            if subsidy_rows
            else "| - | 暂无量化补贴测算 | 0.00 万元 | 待补充企业资质后复算 |"
        )

        local_markdown = (
            f"# 星河智谷产业园定制招商入驻方案书\n\n"
            f"- **目标企业**：{lead['company_name']}\n"
            f"- **所属行业**：{lead['industry']}（资质：{quals}）\n"
            f"- **编制日期**：{date.today().isoformat()}\n"
            f"- **服务园区**：{self.settings.park_name}\n\n"
            f"---\n\n"
            f"## 一、企业需求画像与选址匹配\n\n"
            f"结合贵司 **{lead['required_area_sqm']:.0f} ㎡** 空间需求（团队规模 {lead.get('headcount', 30)} 人，"
            f"期望层高 ≥ {lead.get('min_floor_height_m', 3.5)} m，承重 ≥ {lead.get('min_load_kn', 3.0)} kN/㎡），"
            f"招商方案 Agent 综合匹配推荐首选房源如下：\n\n"
            f"| 房源编号 | 所属楼宇 | 楼宇类型 | 面积 | 层高 / 承重 | 挂牌单价 | 房源底价 |\n"
            f"| :--- | :--- | :--- | :--- | :--- | :--- | :--- |\n"
            f"| **{selected_unit['unit_code']}** | {selected_unit['building_name']} | {selected_unit['building_type']} "
            f"| {selected_unit['area_sqm']:.0f} ㎡ | {selected_unit['floor_height_m']}m / {selected_unit['load_kn']}kN/㎡ "
            f"| {selected_unit['list_rent_per_sqm']:.2f} 元/㎡·月 | {selected_unit['floor_rent_per_sqm']:.2f} 元/㎡·月 |\n\n"
            f"- **匹配评分**：{selected_unit.get('match_score', 90.0)} / 100\n"
            f"- **选址亮点**：{'；'.join(selected_unit.get('reasons') or ['楼宇配套与业态高度匹配'])}\n\n"
            f"## 二、匹配产业政策与条款依据（RAG 核验）\n\n"
            f"{policy_section}\n\n"
            f"### 政策补贴量化测算（预计年度合计 **{subsidy.get('total_estimated_subsidy_wan', 0.0):.2f} 万元**）\n\n"
            f"| 政策编号 | 政策名称 | 估算年度补贴 | 测算口径 |\n"
            f"| :--- | :--- | :--- | :--- |\n"
            f"{subsidy_table}\n\n"
            f"## 三、租金报价与首年净入驻成本测算\n\n"
            f"| 测算科目 | 数值 | 说明 |\n"
            f"| :--- | :--- | :--- |\n"
            f"| 拟报租金单价 | **{quote['proposed_rent_per_sqm']:.2f} 元/㎡·月** | 较挂牌价让利 {quote['discount_pct']:.2f}% |\n"
            f"| 月租金 / 月物业费 | {quote['monthly_rent_yuan']:,.2f} 元 / {quote['monthly_property_fee_yuan']:,.2f} 元 | 租期 {quote['lease_months']} 个月 |\n"
            f"| 装修免租期 | {quote['free_months']} 个月 | 押金（两月租物合计）：{quote['deposit_yuan']:,.2f} 元 |\n"
            f"| 首年总支出（含物业） | {quote['first_year_gross_wan']:.2f} 万元 | 扣除免租期后实付金额 |\n"
            f"| 估算政策补贴抵扣 | -{quote['estimated_annual_subsidy_wan']:.2f} 万元 | 按命中政策条款汇总测算 |\n"
            f"| **首年净入驻成本** | **{quote['first_year_net_wan']:.2f} 万元** | 折合净单价约 **{quote['effective_net_cost_per_sqm']:.2f} 元/㎡·月** |\n\n"
            f"## 四、合规审查意见与入驻交付计划\n\n"
            f"{compliance_note or '本方案符合星河智谷产业园业态准入、政策楼宇适用条件与价格授权标准。'}\n\n"
            f"方案确认签约后，园区企服运营 Agent 将自动联动 **法务财务部、物业工程部、信息化部、企业服务部** "
            f"拆解跨部门入驻交付工单，保障 72 小时内完成合同用印、验房交接、光纤门禁开通及首批政策申报建档。\n"
        )

        # 若配置了外部大模型 API，可在严格锁定核心数值的前提下润色商务摘要
        external_summary = self._call_external(
            db,
            "你是星河智谷产业园资深招商顾问，请基于给定的真实房源、政策与财务测算数据，"
            "用简洁专业的中文写出一段 120 字以内的「核心推荐理由与合作展望」，严禁编造或修改任何数字。",
            f"企业：{lead['company_name']}（{lead['industry']}），房源：{selected_unit['unit_code']}，"
            f"报价：{quote['proposed_rent_per_sqm']}元/㎡·月，补贴：{quote['estimated_annual_subsidy_wan']}万元，"
            f"首年净成本：{quote['first_year_net_wan']}万元。",
            max_tokens=300,
        )
        if external_summary:
            return f"{local_markdown}\n## 五、招商顾问综合建议\n\n{external_summary}\n"
        return local_markdown

    def generate_compliance_summary(self, compliance: dict[str, Any], db: Session | None = None) -> str:
        """输出结构化合规审查结论。"""
        if compliance.get("passed"):
            return (
                f"合规风控 Agent 审查通过：报价 {compliance['proposed_rent_per_sqm']:.2f} 元/㎡·月 "
                f"不低于房源底价 {compliance['floor_rent_per_sqm']:.2f} 元/㎡·月，"
                f"楼宇业态准入与纳入政策适用范围一致，可进入招商专员方案定稿确认。"
            )
        issues = compliance.get("issues") or []
        warnings = compliance.get("warnings") or []
        combined = "；".join(issues + warnings) or "存在价格或条款授权超限项"
        return f"合规风控 Agent 触发拦截：{combined}。需流转至审批主管进行人工特批裁决。"

    def generate_renewal_proposal(
        self,
        *,
        tenant: dict[str, Any],
        policies: list[dict[str, Any]],
        quote: dict[str, Any],
        db: Session | None = None,
    ) -> str:
        """为临期或扩租在园企业生成续约/扩租稳企优惠方案书。"""
        policy_titles = "、".join(f"《{p['title']}》" for p in policies) or "园区存量稳企扶持办法"
        expansion_line = (
            f"- **扩租需求识别**：{tenant.get('expansion_note') or '企业存在明确扩租意向，建议同步锁定同楼栋相邻房源。'}\n"
            if tenant.get("expansion_signal")
            else ""
        )
        return (
            f"# 星河智谷在园企业续约与稳企优惠方案\n\n"
            f"- **在园企业**：{tenant['company_name']}（{tenant['industry']}）\n"
            f"- **当前房源**：{tenant['unit_code']}（{tenant['building_name']}，{tenant['area_sqm']:.0f} ㎡）\n"
            f"- **合同到期日**：{tenant['lease_end_date']}（剩余 **{tenant['days_until_expiry']} 天**）\n"
            f"{expansion_line}\n"
            f"## 建议续约条件\n\n"
            f"- **建议续约单价**：{quote['proposed_rent_per_sqm']:.2f} 元/㎡·月（免租期 {quote['free_months']} 个月）\n"
            f"- **首年净成本测算**：{quote['first_year_net_wan']:.2f} 万元（已计入 {quote['estimated_annual_subsidy_wan']:.2f} 万元政策扶持）\n"
            f"- **匹配政策依据**：{policy_titles}\n\n"
            f"经审批主管核准后，企服运营 Agent 将自动下发企服专员跟进工单并安排商务拜访。\n"
        )
