"""园区智营罗盘（ParkOps Agent）大模型客户端（OpenAI 兼容接口优先，内置本地确定性汇总兜底）。"""

from __future__ import annotations

import logging
from typing import Any

from openai import OpenAI
from sqlalchemy.orm import Session

from app.api.routes_park import get_effective_runtime_config
from app.core.config import Settings

logger = logging.getLogger(__name__)


class ParkLLMClient:
    """支持按系统配置热切换外部 OpenAI 兼容 API 与内置本地引擎。"""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _call_external(
        self,
        db: Session | None,
        system_prompt: str,
        user_prompt: str,
        *,
        max_tokens: int = 800,
    ) -> str | None:
        if db is not None:
            cfg = get_effective_runtime_config(self.settings, db)
            base_url, api_key, model = cfg["llm_base_url"], cfg["llm_api_key"], cfg["llm_model"]
        else:
            base_url = self.settings.llm_base_url.strip()
            api_key = self.settings.llm_api_key.strip()
            model = self.settings.llm_model.strip() or "deepseek-chat"
        if not (base_url and api_key):
            return None
        try:
            client = OpenAI(api_key=api_key, base_url=base_url, timeout=20.0)
            resp = client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.2,
                max_tokens=max_tokens,
            )
            text = resp.choices[0].message.content if resp.choices else None
            return text.strip() if text else None
        except Exception as exc:
            logger.warning("外部大模型 API 调用失败，已安全切换本地确定性汇总引擎: %s", exc)
            return None

    def synthesize_supervisor_reply(
        self,
        *,
        user_message: str,
        active_agents: list[str],
        outputs: dict[str, Any],
        pending_write: dict[str, Any] | None = None,
        db: Session | None = None,
    ) -> str:
        """将 3 个专业 Agent 的确定性 MCP 返回结果汇总为结构化中文答复。"""
        sections: list[str] = []

        # 1. ParkInsightAgent 经营分析结果
        insight = outputs.get("ParkInsightAgent")
        if insight:
            if insight.get("blocked"):
                sections.append(f"### 经营分析（权限拦截）\n- {insight['error']}")
            else:
                lines = ["### 一、园区经营与空置态势（ParkInsightAgent · L0 只读）"]
                kpis = insight.get("kpis")
                if kpis:
                    lines.append(
                        f"- **整体出租率**：`{kpis['occupancy_rate_pct']}%`（空置率 `{kpis['vacancy_rate_pct']}%`），"
                        f"已租 **{kpis['leased_units']}/{kpis['total_units']}** 单元，在园企业 **{kpis['enterprise_count']}** 家，"
                        f"月度租金营收约 **{kpis['monthly_rent_revenue_wan']} 万元**。"
                    )
                    lines.append(
                        f"- **空置去化关注**：当前空置 **{kpis['vacant_units']}** 单元（合计 {kpis['vacant_area_sqm']}㎡），"
                        f"其中空置超 30 天单元 **{kpis['vacant_over_30d_units']}** 个。"
                    )
                occ = insight.get("occupancy")
                if occ and occ.get("buildings"):
                    b_summary = "；".join(
                        f"{b['building_code']}({b['occupancy_rate_pct']}%，超{occ['min_vacant_days']}天空置 {b['matched_vacant_count']}套)"
                        for b in occ["buildings"]
                    )
                    lines.append(f"- **分楼宇出租与空置明细**：{b_summary}。")
                dist = insight.get("distribution")
                if dist and dist.get("by_industry"):
                    top_ind = "、".join(
                        f"{item['industry']} {item['count']} 家" for item in dist["by_industry"][:5]
                    )
                    lines.append(
                        f"- **企业行业分布**：{top_ind}（累计团队 {dist['total_headcount']} 人，年营收 {dist['total_annual_revenue_wan']} 万元）。"
                    )
                sections.append("\n".join(lines))

        # 2. AssetDecisionAgent 招商匹配与测算结果
        asset = outputs.get("AssetDecisionAgent")
        if asset:
            if asset.get("blocked"):
                sections.append(f"### 招商匹配与测算（权限拦截）\n- {asset['error']}")
            else:
                lines = ["### 二、空置空间匹配与租赁测算（AssetDecisionAgent）"]
                vacant = asset.get("vacant_spaces")
                if vacant and vacant.get("spaces"):
                    lines.append(f"- **筛选到符合条件的空置空间（共 {vacant['count']} 套，展示前 5 套）**：")
                    for sp in vacant["spaces"][:5]:
                        lines.append(
                            f"  - `{sp['unit_code']}`（{sp['building_name']} · {sp['building_type']}）："
                            f"**{sp['area_sqm']:.0f}㎡**，挂牌 {sp['list_rent_per_sqm']}元/㎡·月，已空置 **{sp['vacant_days']} 天**"
                        )
                matched = asset.get("match_result")
                if matched and matched.get("recommendations"):
                    lines.append(
                        f"- **为「{matched['company_name']}」（{matched['industry']}，需求 {matched['required_area_sqm']:.0f}㎡）推荐房源**："
                    )
                    for rec in matched["recommendations"][:3]:
                        lines.append(
                            f"  - **`{rec['unit_code']}`**（{rec['building_name']}，{rec['area_sqm']:.0f}㎡，评分 **{rec['match_score']}**）：{'；'.join(rec['reasons'])}"
                        )
                plan = asset.get("lease_plan")
                if plan and plan.get("ok"):
                    lines.append(
                        f"- **{plan['lease_months']} 个月租赁测算草稿（`{plan['unit_code']}`）**："
                        f"拟测算单价 **{plan['proposed_rent_per_sqm']} 元/㎡·月**，免租 **{plan['free_months']} 个月**，"
                        f"月租 {plan['monthly_rent_yuan']:,.0f} 元 + 月物业费 {plan['monthly_property_fee_yuan']:,.0f} 元，"
                        f"{plan['lease_months']} 个月总支出约 **{plan['total_gross_wan']} 万元**，"
                        f"扣除首年预估政策补贴 {plan['estimated_first_year_subsidy_wan']} 万元后净成本约 **{plan['total_net_cost_wan']} 万元**。"
                    )
                    lines.append(f"  > *{plan['disclaimer']}*")
                sections.append("\n".join(lines))

        # 3. EnterpriseServiceAgent 政策 RAG、档案与统一工单结果
        service = outputs.get("EnterpriseServiceAgent")
        if service:
            lines = ["### 三、企业综合服务与政策依据（EnterpriseServiceAgent）"]
            rag = service.get("policy_rag")
            if rag:
                if rag.get("evidence_sufficient"):
                    lines.append(
                        f"- **Policy RAG 检索命中（已过滤过期与无权文档，最高精排分 {rag['top_score']:.2f}）**："
                    )
                    for hit in rag.get("hits", [])[:3]:
                        excerpt = str(hit.get("parent_content") or hit.get("snippet", "")).replace("\n", " ")[:180]
                        lines.append(f"  - **{hit['citation']}**：{excerpt}…")
                    if rag.get("disclaimer"):
                        lines.append(f"  > *{rag['disclaimer']}*")
                else:
                    lines.append(f"- **证据质检拦截（拒答兜底）**：{rag.get('fallback_notice')}")

            profile = service.get("enterprise_profile")
            if profile and profile.get("found"):
                lines.append(
                    f"- **企业身份核验**：{profile['company_name']}（承租 `{profile['unit_code']}` · {profile['building_name']}，"
                    f"联系人 {profile['contact_name']}，物业维保覆盖：{'、'.join(profile['property_service_scope'][:2])}等）。"
                )
            elif profile and profile.get("blocked"):
                lines.append(f"- **企业档案权限拦截**：{profile['error']}")

            tickets = service.get("ticket_status")
            if tickets and tickets.get("tickets"):
                lines.append(f"- **统一工单进度查询（命中 {tickets['count']} 条）**：")
                for tk in tickets["tickets"][:4]:
                    lines.append(
                        f"  - `{tk['ticket_no']}` [{tk['ticket_type']}] {tk['title']} → 状态：**{tk['status']}**（处理人：{tk['assignee_name']}）"
                    )

            status_upd = service.get("status_update")
            if status_upd:
                if status_upd.get("ok"):
                    lines.append(
                        f"- **工单状态已更新**：`{status_upd['ticket_no']}` 已按合法状态机流转至 **`{status_upd['status']}`**。"
                    )
                else:
                    lines.append(f"- **状态流转拦截**：{status_upd.get('error')}")

            if len(lines) > 1:
                sections.append("\n".join(lines))

        if pending_write:
            risk = pending_write.get("risk_level", "L1")
            label = pending_write.get("action_label", pending_write.get("tool_name", "写操作"))
            if risk == "L1":
                sections.append(
                    f"---\n**【L1 黄灯预览 · 等待本人确认】** 已生成「{label}」操作预览并存盘至 PostgreSQL，"
                    f"请在下方确认卡片核对参数后点击 **确认执行**、**修改重检** 或 **取消**。"
                )
            else:
                sections.append(
                    f"---\n**【L2 红灯审批 · 已进入待办队列】**「{label}」涉及内部资源调度或结案权限，已存盘等待授权管理员（物业企服调度员 / 园区总经理）审批放行。"
                )

        body = "\n\n".join(sections) if sections else "已完成本次需求分析，如需进一步筛选房源、查询政策或办理企服工单请随时告知。"

        # 若配置外部大模型 API，仅补充一句简洁行动建议，绝不篡改工具数值
        ext = self._call_external(
            db,
            "你是园区智营罗盘 Supervisor，请基于下方已核验的真实工具结果，补充一句不超过 60 字的简洁下一步行动建议，严禁修改任何数字或单号。",
            f"用户问题：{user_message}\n已汇总结果：{body[:1000]}",
            max_tokens=160,
        )
        if ext:
            return f"{body}\n\n> **智能协同建议**：{ext}"
        return body
