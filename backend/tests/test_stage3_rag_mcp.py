"""阶段 3 自动化测试：MD/TXT/PDF 政策解析切片、混合 RAG 检索与 FastMCP 11 工具服务。"""

from __future__ import annotations

import io

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.services.policy_rag import chunk_policy_text, extract_text_from_upload


def _build_client() -> TestClient:
    settings = Settings(_env_file=None)
    app = create_app(
        settings,
        database_url="sqlite+pysqlite:///:memory:",
        use_in_memory_vector_store=True,
        enable_redis=False,
        use_memory_checkpointer=True,
        enable_scheduler=False,
    )
    return TestClient(app)


def _auth_header(client: TestClient, role: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/switch-role", json={"role": role})
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _make_minimal_pdf_bytes(text: str) -> bytes:
    """构造标准微型 PDF 字节流用于验证 pypdf 真实解析能力。"""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin-1")
    buf = io.BytesIO()
    buf.write(b"%PDF-1.4\n")
    offsets: list[int] = []

    def _add_obj(obj_bytes: bytes) -> None:
        offsets.append(buf.tell())
        buf.write(obj_bytes)

    _add_obj(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    _add_obj(b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n")
    _add_obj(
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>\nendobj\n"
    )
    _add_obj(b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n")
    _add_obj(
        b"5 0 obj\n<< /Length "
        + str(len(stream)).encode("ascii")
        + b" >>\nstream\n"
        + stream
        + b"\nendstream\nendobj\n"
    )
    xref_pos = buf.tell()
    buf.write(f"xref\n0 {len(offsets) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets:
        buf.write(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.write(
        f"trailer\n<< /Size {len(offsets) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "ascii"
        )
    )
    return buf.getvalue()


def test_policy_text_extraction_md_txt_pdf_and_chunking() -> None:
    """应正确解析 MD/TXT/PDF 政策文本并保留章节标题切片。"""
    md_text = "# 第一章 补贴标准\n" + ("高新技术企业享受租金 30% 补贴。" * 30)
    extracted_md = extract_text_from_upload("rule.md", md_text.encode("utf-8"))
    assert "高新技术企业" in extracted_md
    chunks = chunk_policy_text(extracted_md, chunk_size=180, overlap=30)
    assert len(chunks) >= 2
    assert all("第一章 补贴标准" in c for c in chunks)

    pdf_bytes = _make_minimal_pdf_bytes("Xinghe Park AI Subsidy 30 Percent")
    extracted_pdf = extract_text_from_upload("policy.pdf", pdf_bytes)
    assert "Xinghe Park AI Subsidy" in extracted_pdf


def test_policy_upload_hybrid_search_and_delete() -> None:
    """支持上传政策文档入库、混合 RAG 检索命中原文出处及管理员删除。"""
    with _build_client() as client:
        admin_headers = _auth_header(client, "admin")

        # 检索预置人工智能政策
        search_resp = client.post(
            "/api/v1/policies/search",
            json={
                "query": "人工智能 高新技术企业 首年租金补贴",
                "industry": "人工智能",
                "qualifications": ["高新技术企业"],
                "building_type": "研发办公",
            },
        )
        assert search_resp.status_code == 200
        hits = search_resp.json()["hits"]
        assert len(hits) >= 1
        assert hits[0]["policy_code"] == "XH-POL-2026-01"
        assert "30%" in hits[0]["snippet"] or "租金" in hits[0]["snippet"]

        # 上传新政策 Markdown 文档
        upload_resp = client.post(
            "/api/v1/policies/upload",
            headers=admin_headers,
            files={
                "file": (
                    "low_altitude_policy.md",
                    "# 第一章 低空经济专项\n对入驻星河智谷的无人机与低空经济企业给予首年 35% 租金减免，上限 75 万元。".encode(
                        "utf-8"
                    ),
                    "text/markdown",
                )
            },
            data={
                "policy_code": "XH-POL-2026-99",
                "title": "星河智谷低空经济与无人机产业专项扶持办法",
                "category": "租金补贴",
                "applicable_industries": "低空经济,无人机",
                "applicable_qualifications": "高新技术企业",
                "applicable_building_types": "研发办公,智能制造厂房",
                "max_subsidy_amount": "75",
                "subsidy_rate": "0.35",
            },
        )
        assert upload_resp.status_code == 201
        created = upload_resp.json()
        assert created["chunk_count"] >= 1

        # 立即检索新上传政策
        search_new = client.post(
            "/api/v1/policies/search",
            json={"query": "无人机 低空经济 租金减免", "industry": "低空经济"},
        ).json()
        assert search_new["hits"][0]["policy_code"] == "XH-POL-2026-99"

        # 管理员删除
        del_resp = client.delete(f"/api/v1/policies/{created['id']}", headers=admin_headers)
        assert del_resp.status_code == 200
        assert del_resp.json()["deleted"] is True


def test_mcp_tool_catalog_and_core_tool_invocations() -> None:
    """MCP 工具中心应注册全部 11 个标准工具并正确执行房源、测算、合规、拆单与巡检。"""
    with _build_client() as client:
        catalog = client.get("/api/v1/mcp/tools").json()
        assert catalog["total_tools"] == 11
        assert catalog["endpoint"] == "/mcp"

        headers = _auth_header(client, "leasing_manager")

        # 1. 检索机器人厂房房源
        units_res = client.post(
            "/api/v1/mcp/tools/search_units/invoke",
            headers=headers,
            json={
                "arguments": {
                    "required_area_sqm": 820,
                    "industry": "机器人",
                    "budget_per_sqm": 50,
                    "min_floor_height_m": 6.0,
                    "min_load_kn": 10.0,
                }
            },
        ).json()["result"]
        assert units_res["count"] >= 1
        top_unit = units_res["candidates"][0]
        assert top_unit["building_code"] == "B2"

        # 2. 确定性报价测算
        quote_res = client.post(
            "/api/v1/mcp/tools/calculate_lease_quote/invoke",
            headers=headers,
            json={
                "arguments": {
                    "unit_id": top_unit["unit_id"],
                    "proposed_rent_per_sqm": 50.0,
                    "free_months": 1,
                    "estimated_annual_subsidy_wan": 20.0,
                }
            },
        ).json()["result"]
        assert quote_res["ok"] is True
        assert quote_res["first_year_net_wan"] < quote_res["first_year_gross_wan"]

        # 3. 合规底价红线拦截（50 < 54 必须触发主管特批）
        comp_res = client.post(
            "/api/v1/mcp/tools/check_compliance_rules/invoke",
            headers=headers,
            json={
                "arguments": {
                    "unit_id": top_unit["unit_id"],
                    "industry": "机器人",
                    "proposed_rent_per_sqm": 50.0,
                    "free_months": 1,
                    "policy_codes": ["XH-POL-2026-02"],
                }
            },
        ).json()["result"]
        assert comp_res["passed"] is False
        assert comp_res["requires_director_approval"] is True
        assert any("底价" in issue for issue in comp_res["issues"])

        # 4. 租户巡检预警
        scan_res = client.post(
            "/api/v1/mcp/tools/scan_tenant_alerts/invoke",
            headers=headers,
            json={"arguments": {"expiring_days_threshold": 90}},
        ).json()["result"]
        assert scan_res["newly_created_count"] >= 3

        # 5. 验证调用次数已实时累加
        updated_catalog = client.get("/api/v1/mcp/tools").json()
        search_meta = next(t for t in updated_catalog["tools"] if t["name"] == "search_units")
        assert search_meta["call_count"] >= 1


def test_fastmcp_streamable_http_protocol_endpoint() -> None:
    """挂载于 /mcp 的标准 FastMCP Streamable HTTP 端点应响应 JSON-RPC tools/list 与 tools/call。"""
    with _build_client() as client:
        mcp_headers = {
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        }
        list_resp = client.post(
            "/mcp/",
            headers=mcp_headers,
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
        )
        assert list_resp.status_code == 200
        tools = list_resp.json()["result"]["tools"]
        assert len(tools) == 11
        assert "search_units" in {t["name"] for t in tools}

        call_resp = client.post(
            "/mcp/",
            headers=mcp_headers,
            json={
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "search_units",
                    "arguments": {"required_area_sqm": 550, "industry": "人工智能"},
                },
            },
        )
        assert call_resp.status_code == 200
        assert "result" in call_resp.json()
