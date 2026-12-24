"""园区智营罗盘（ParkOps Agent）全链路大模型客户端。

统一从根目录 .env (Settings) 读取配置：
1. Supervisor 意图路由与参数槽位抽取：外部大模型结构化 JSON 优先 + 确定性规则安全兜底
2. Policy RAG 政策问答与多 Agent 结果汇总：外部大模型生成自然语言答复优先（强约束不篡改真实数字/单号/政策编号）+ 本地确定性模板兜底
3. 一键连通性测试：实时探测外部 OpenAI 兼容接口连通状态与响应耗时
"""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

from openai import OpenAI
from sqlalchemy.orm import Session

from app.core.config import Settings

logger = logging.getLogger(__name__)

_ALLOWED_AGENTS = frozenset({"ParkInsightAgent", "AssetDecisionAgent", "EnterpriseServiceAgent"})
_ALLOWED_WRITE_ACTIONS = frozenset(
    {
        "create_leasing_followup_task",
        "create_service_ticket",
        "assign_ticket",
        "close_ticket",
    }
)
_ALLOWED_TICKET_TYPES = frozenset({"policy_application", "enterprise_request", "repair_request"})


def _extract_json_object(raw_text: str) -> dict[str, Any] | None:
    """从大模型输出中提取合法 JSON 对象（兼容 ```json 代码块包裹）。"""
    text = (raw_text or "").strip()
    if not text:
        return None
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    candidate = fenced.group(1) if fenced else text
    start = candidate.find("{")
    end = candidate.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None
    try:
        parsed = json.loads(candidate[start : end + 1])
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


class ParkLLMClient:
    """全链路大模型客户端（以 .env 为唯一配置源，支持外部 API 优先 + 本地引擎自动降级）。"""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.last_route_engine: str = "内置本地引擎"
        self.last_reply_engine: str = "内置本地引擎"

    @property
    def is_external_enabled(self) -> bool:
        return bool(self.settings.llm_base_url.strip() and self.settings.llm_api_key.strip())

    def _build_client(self, timeout: float | None = None) -> OpenAI:
        return OpenAI(
            api_key=self.settings.llm_api_key.strip(),
            base_url=self.settings.llm_base_url.strip(),
            timeout=timeout or float(self.settings.llm_timeout_seconds),
        )

    def _call_external(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        max_tokens: int = 1000,
        temperature: float | None = None,
    ) -> tuple[str | None, str | None]:
        """调用 .env 中配置的外部 OpenAI 兼容大模型，返回 (文本内容, 失败原因)。"""
        if not self.is_external_enabled:
            return None, "未在 .env 配置外部大模型 Key"
        model = self.settings.llm_model.strip() or "deepseek-chat"
        temp = self.settings.llm_temperature if temperature is None else temperature
        try:
            client = self._build_client()
            resp = client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=temp,
                max_tokens=max_tokens,
            )
            text = resp.choices[0].message.content if resp.choices else None
            if text and text.strip():
                return text.strip(), None
            return None, "模型返回空内容"
        except Exception as exc:
            logger.warning("外部大模型 API 调用失败，已安全切换内置本地引擎: %s", exc)
            return None, str(exc)

    def route_and_extract_intent(
        self,
        *,
        user_message: str,
        user_role: str,
        session_ctx: dict[str, Any],
        conversation_history: list[dict[str, str]] | None = None,
    ) -> tuple[list[str], dict[str, Any], str] | None:
        """优先调用外部大模型完成 Supervisor 意图路由与参数槽位抽取（融合最近多轮对话历史）。

        返回 (agents, intent_dict, engine_label)；未配置外部 Key 或异常时返回 None 交由规则引擎兜底。
        """
        if not self.is_external_enabled:
            self.last_route_engine = "内置本地引擎（.env 未配置外部大模型）"
            return None

        system_prompt = (
            "你是「园区智营罗盘（ParkOps Agent）」的 Supervisor 调度路由器。"
            "请根据用户问题、最近多轮对话历史与结构化会话上下文，输出严格合法的 JSON 对象（不要输出任何额外说明），字段规范如下：\n"
            "{\n"
            '  "active_agents": ["ParkInsightAgent" | "AssetDecisionAgent" | "EnterpriseServiceAgent"],\n'
            '  "need_kpis": bool, "need_occupancy": bool, "need_distribution": bool,\n'
            '  "need_vacant_spaces": bool, "need_match": bool, "need_lease_plan": bool,\n'
            '  "need_policy_rag": bool, "need_profile": bool, "need_ticket_status": bool,\n'
            '  "write_action": null | "create_leasing_followup_task" | "create_service_ticket" | "assign_ticket" | "close_ticket",\n'
            '  "direct_status_update": null | "in_progress" | "resolved",\n'
            '  "ticket_type": null | "policy_application" | "enterprise_request" | "repair_request",\n'
            '  "unit_code": string|null, "ticket_no": string|null, "company_name": string|null,\n'
            '  "assignee_name": string|null, "min_vacant_days": int|null, "lease_months": int|null, "required_area_sqm": number|null\n'
            "}\n"
            "路由原则：\n"
            "1. 按需最小唤醒：经营KPI/出租率/行业分布 -> ParkInsightAgent；筛房/空置房/匹配/算租金/招商回访任务 -> AssetDecisionAgent；政策咨询/企业档案/报修/工单查询/派单/关单 -> EnterpriseServiceAgent。\n"
            "2. 只有当用户明确要求创建招商任务、报修/提交工单、派单或关单时才设置 write_action，纯查询绝不设置 write_action。\n"
            "3. 如用户使用“刚才那套/签5年呢/改派给李师傅”等指代追问，请结合历史对话与上下文补全槽位。"
        )
        recent_turns = [
            f"{m.get('role', 'user')}: {str(m.get('content', ''))[:240]}"
            for m in (conversation_history or [])[-6:]
        ]
        history_block = "\n".join(recent_turns) if recent_turns else "（首轮对话）"
        user_prompt = (
            f"当前角色：{user_role}\n"
            f"结构化上下文：{json.dumps(session_ctx, ensure_ascii=False)}\n"
            f"最近多轮对话历史：\n{history_block}\n"
            f"用户本轮指令：{user_message}"
        )
        raw, err = self._call_external(system_prompt, user_prompt, max_tokens=2048, temperature=0.0)
        if not raw:
            self.last_route_engine = f"内置本地引擎（外部路由降级：{err}）"
            return None

        parsed = _extract_json_object(raw)
        if not parsed:
            self.last_route_engine = "内置本地引擎（外部路由 JSON 解析降级）"
            return None

        raw_agents = parsed.get("active_agents") or []
        agents = [a for a in raw_agents if isinstance(a, str) and a in _ALLOWED_AGENTS]
        if not agents:
            self.last_route_engine = "内置本地引擎（外部路由空结果降级）"
            return None

        intent: dict[str, Any] = {}
        for flag in (
            "need_kpis",
            "need_occupancy",
            "need_distribution",
            "need_vacant_spaces",
            "need_match",
            "need_lease_plan",
            "need_policy_rag",
            "need_profile",
            "need_ticket_status",
        ):
            if parsed.get(flag) is True:
                intent[flag] = True

        if parsed.get("write_action") in _ALLOWED_WRITE_ACTIONS:
            intent["write_action"] = parsed["write_action"]
        if parsed.get("direct_status_update") in ("in_progress", "resolved"):
            intent["direct_status_update"] = parsed["direct_status_update"]
        if parsed.get("ticket_type") in _ALLOWED_TICKET_TYPES:
            intent["ticket_type"] = parsed["ticket_type"]

        for str_key in ("unit_code", "ticket_no", "company_name", "assignee_name"):
            val = parsed.get(str_key)
            if isinstance(val, str) and val.strip():
                intent[str_key] = val.strip().upper() if str_key in ("unit_code", "ticket_no") else val.strip()

        for num_key in ("min_vacant_days", "lease_months"):
            val = parsed.get(num_key)
            if isinstance(val, (int, float)) and val > 0:
                intent[num_key] = int(val)
        if isinstance(parsed.get("required_area_sqm"), (int, float)) and parsed["required_area_sqm"] > 0:
            intent["required_area_sqm"] = float(parsed["required_area_sqm"])

        model_name = self.settings.llm_model.strip() or "deepseek-chat"
        engine_label = f"外部大模型 ({model_name})"
        self.last_route_engine = engine_label
        return agents, intent, engine_label

    def _build_deterministic_reply(
        self,
        *,
        outputs: dict[str, Any],
        pending_write: dict[str, Any] | None = None,
    ) -> str:
        """基于 3 个 Agent 返回的真实 MCP 工具结果生成确定性结构化中文答复（本地引擎与兜底模板）。"""
        sections: list[str] = []

        # 1. 经营与空置分析结果
        insight = outputs.get("ParkInsightAgent")
        if insight:
            if insight.get("blocked"):
                sections.append(f"### 经营数据访问提示\n- {insight['error']}")
            else:
                lines = ["### 园区经营与空间去化概况"]
                kpis = insight.get("kpis")
                if kpis:
                    lines.append(
                        f"- **整体出租率**：**{kpis['occupancy_rate_pct']}%**（空置率 {kpis['vacancy_rate_pct']}%），"
                        f"在租 **{kpis['leased_units']}/{kpis['total_units']}** 套单元，在园企业 **{kpis['enterprise_count']}** 家，"
                        f"月度租金营收约 **{kpis['monthly_rent_revenue_wan']} 万元**。"
                    )
                    lines.append(
                        f"- **重点去化房源**：当前空置 **{kpis['vacant_units']}** 套（合计 {kpis['vacant_area_sqm']}㎡），"
                        f"其中空置超过 30 天单元 **{kpis['vacant_over_30d_units']}** 套。"
                    )
                occ = insight.get("occupancy")
                if occ and occ.get("buildings"):
                    b_summary = "；".join(
                        f"{b['building_code']} 栋 {b['occupancy_rate_pct']}%（超 {occ['min_vacant_days']} 天空置 {b['matched_vacant_count']} 套）"
                        for b in occ["buildings"]
                    )
                    lines.append(f"- **各楼宇出租与空置分布**：{b_summary}。")
                dist = insight.get("distribution")
                if dist and dist.get("by_industry"):
                    top_ind = "、".join(
                        f"{item['industry']} {item['count']} 家" for item in dist["by_industry"][:5]
                    )
                    lines.append(
                        f"- **主导产业分布**：{top_ind}（累计入驻团队 {dist['total_headcount']} 人，年产值/营收 {dist['total_annual_revenue_wan']} 万元）。"
                    )
                sections.append("\n".join(lines))

        # 2. 招商匹配与测算结果
        asset = outputs.get("AssetDecisionAgent")
        if asset:
            if asset.get("blocked"):
                sections.append(f"### 招商数据访问提示\n- {asset['error']}")
            else:
                lines = ["### 空间房源推荐与租赁方案测算"]
                vacant = asset.get("vacant_spaces")
                if vacant and vacant.get("spaces"):
                    lines.append(f"- **符合条件的空置房源（共 {vacant['count']} 套，优先列出前 5 套）**：")
                    for sp in vacant["spaces"][:5]:
                        lines.append(
                            f"  - **{sp['unit_code']}**（{sp['building_name']} · {sp['building_type']}）："
                            f"{sp['area_sqm']:.0f}㎡，挂牌 {sp['list_rent_per_sqm']} 元/㎡·月，已空置 **{sp['vacant_days']} 天**"
                        )
                matched = asset.get("match_result")
                if matched and matched.get("recommendations"):
                    lines.append(
                        f"- **为「{matched['company_name']}」（{matched['industry']}，需求 {matched['required_area_sqm']:.0f}㎡）精选房源**："
                    )
                    for rec in matched["recommendations"][:3]:
                        lines.append(
                            f"  - **{rec['unit_code']}**（{rec['building_name']}，{rec['area_sqm']:.0f}㎡，匹配度 **{rec['match_score']} 分**）：{'；'.join(rec['reasons'])}"
                        )
                plan = asset.get("lease_plan")
                if plan and plan.get("ok"):
                    lines.append(
                        f"- **{plan['lease_months']} 个月租赁费用测算（{plan['unit_code']}）**："
                        f"建议洽谈单价 **{plan['proposed_rent_per_sqm']} 元/㎡·月**，免租期 **{plan['free_months']} 个月**，"
                        f"月租金 {plan['monthly_rent_yuan']:,.0f} 元，月物业费 {plan['monthly_property_fee_yuan']:,.0f} 元；"
                        f"{plan['lease_months']} 个月总投入约 **{plan['total_gross_wan']} 万元**，"
                        f"结合首年预估政策补贴 {plan['estimated_first_year_subsidy_wan']} 万元，实际净成本约 **{plan['total_net_cost_wan']} 万元**。"
                    )
                    lines.append(f"  > {plan['disclaimer']}")
                sections.append("\n".join(lines))

        # 3. 政策依据与企业服务结果
        service = outputs.get("EnterpriseServiceAgent")
        if service:
            lines = ["### 现行扶持政策与企业服务"]
            rag = service.get("policy_rag")
            if rag:
                if rag.get("evidence_sufficient"):
                    lines.append("- **已为您检索到以下现行有效政策条款**：")
                    for hit in rag.get("hits", [])[:3]:
                        excerpt = str(hit.get("parent_content") or hit.get("snippet", "")).replace("\n", " ")[:180]
                        lines.append(f"  - **{hit['citation']}**：{excerpt}…")
                    if rag.get("disclaimer"):
                        lines.append(f"  > {rag['disclaimer']}")
                else:
                    lines.append(f"- **政策核验提示**：{rag.get('fallback_notice')}")

            profile = service.get("enterprise_profile")
            if profile and profile.get("found"):
                lines.append(
                    f"- **企业档案核验**：{profile['company_name']}（承租 **{profile['unit_code']}** · {profile['building_name']}，"
                    f"联系人 {profile['contact_name']}，物业维保包含：{'、'.join(profile['property_service_scope'][:2])}等）。"
                )
            elif profile and profile.get("blocked"):
                lines.append(f"- **权限提示**：{profile['error']}")

            scope_rej = service.get("scope_rejected")
            if scope_rej:
                lines.append(
                    f"- **非物业维保边界提示**：经核验企业档案（{scope_rej['company_name']} · {scope_rej['unit_code']}），"
                    f"该报修事项**不属于园区物业标准免费维保范围**（{scope_rej['note']}）。"
                    "系统已自动拦截并免于创建免费物业工单，建议由企业 IT/设备维保商处理，或联系园区企服中心协助对接第三方有偿服务。"
                )

            tickets = service.get("ticket_status")
            if tickets and tickets.get("tickets"):
                lines.append(f"- **关联服务工单进度（共 {tickets['count']} 条）**：")
                for tk in tickets["tickets"][:4]:
                    lines.append(
                        f"  - **{tk['ticket_no']}** {tk['title']} — 当前状态：**{tk['status']}**（负责人：{tk['assignee_name'] or '待分配'}）"
                    )

            status_upd = service.get("status_update")
            if status_upd:
                if status_upd.get("ok"):
                    lines.append(
                        f"- **工单状态已更新**：{status_upd['ticket_no']} 已更新为 **{status_upd['status']}**。"
                    )
                else:
                    lines.append(f"- **状态更新提示**：{status_upd.get('error')}")

            if len(lines) > 1:
                sections.append("\n".join(lines))

        if pending_write:
            risk = pending_write.get("risk_level", "L1")
            label = pending_write.get("action_label", pending_write.get("tool_name", "业务操作"))
            if risk == "L1":
                sections.append(
                    f"---\n**待确认业务单据**：已为您草拟「{label}」业务单据，请在下方核对信息后点击 **确认提交**，如需调整可直接修改参数。"
                )
            else:
                sections.append(
                    f"---\n**待管理员审批**：「{label}」涉及内部工单调度或结案归档，已提交审批队列，请由授权负责人核准后执行。"
                )

        return (
            "\n\n".join(sections)
            if sections
            else "已完成本次需求分析，如需进一步筛选房源、查询政策或办理企服工单请随时告知。"
        )

    def synthesize_supervisor_reply(
        self,
        *,
        user_message: str,
        active_agents: list[str],
        outputs: dict[str, Any],
        pending_write: dict[str, Any] | None = None,
        db: Session | None = None,
        conversation_history: list[dict[str, str]] | None = None,
    ) -> str:
        """将 3 个专业 Agent 的真实 MCP 返回结果汇总为结构化中文答复（外部大模型优先，本地模板自动兜底）。"""
        _ = db  # 保持调用签名兼容；配置统一来自 .env
        deterministic = self._build_deterministic_reply(outputs=outputs, pending_write=pending_write)

        if not self.is_external_enabled:
            self.last_reply_engine = "内置本地引擎"
            return deterministic

        recent_turns = [
            f"{m.get('role', 'user')}: {str(m.get('content', ''))[:160]}"
            for m in (conversation_history or [])[-4:]
        ]
        history_hint = ("\n最近对话背景：\n" + "\n".join(recent_turns)) if recent_turns else ""

        system_prompt = (
            "你是「园区智营罗盘（ParkOps Agent）」的首席运营顾问。"
            "下方已为业务人员整理好了各专业 Agent 的真实工具明细数据，请勿重复罗列全部原始明细，"
            "只需基于这些已核验事实，直接给出 **2~3 条精炼、可落地的核心洞察与下一步行动建议**（总计控制在 180 字以内，简短思考、直接输出）。\n"
            "红线约束：严禁编造或修改任何数字、单元号、工单号或政策编号；如提示无权调用或证据不足，仅说明合规处理建议。"
        )
        user_prompt = (
            f"用户问题：{user_message}{history_hint}\n"
            f"已唤醒 Agent：{', '.join(active_agents)}\n"
            f"已核验事实摘要：\n{deterministic[:1800]}"
        )
        ext, err = self._call_external(system_prompt, user_prompt, max_tokens=2048)
        if ext:
            model_name = self.settings.llm_model.strip() or "deepseek-chat"
            self.last_reply_engine = f"外部大模型 ({model_name})"
            return f"{deterministic}\n\n---\n### 运营建议与下一步动作\n{ext}"

        self.last_reply_engine = f"内置本地引擎（外部汇总降级：{err}）"
        return deterministic

    def test_connection(self) -> dict[str, Any]:
        """实时探测 .env 中配置的外部大模型 API 连通性与响应耗时。"""
        model = self.settings.llm_model.strip() or "deepseek-chat"
        base_url = self.settings.llm_base_url.strip()
        if not self.is_external_enabled:
            return {
                "service": "llm",
                "label": "推理大模型（OpenAI 兼容）",
                "mode": "local",
                "status": "fallback_local",
                "model": model,
                "base_url": base_url,
                "latency_ms": None,
                "detail": "未在根目录 .env 填写 LLM_BASE_URL 与 LLM_API_KEY，当前正常运行内置本地引擎。",
            }

        started = time.perf_counter()
        try:
            client = self._build_client(timeout=min(12.0, float(self.settings.llm_timeout_seconds)))
            resp = client.chat.completions.create(
                model=model,
                messages=[{"role": "user", "content": "请回复 OK"}],
                max_tokens=128,
                temperature=0.0,
            )
            elapsed = round((time.perf_counter() - started) * 1000.0, 2)
            sample = (resp.choices[0].message.content or "").strip() if resp.choices else ""
            return {
                "service": "llm",
                "label": "推理大模型（OpenAI 兼容）",
                "mode": "external",
                "status": "connected",
                "model": model,
                "base_url": base_url,
                "latency_ms": elapsed,
                "detail": f"外部大模型连通成功，返回样例：「{sample[:30] or 'OK'}」",
            }
        except Exception as exc:
            elapsed = round((time.perf_counter() - started) * 1000.0, 2)
            return {
                "service": "llm",
                "label": "推理大模型（OpenAI 兼容）",
                "mode": "external",
                "status": "error",
                "model": model,
                "base_url": base_url,
                "latency_ms": elapsed,
                "detail": f"外部接口调用失败（对话将自动降级内置本地引擎）：{exc}",
            }
