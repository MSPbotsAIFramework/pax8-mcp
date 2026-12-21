import json
from unittest.mock import AsyncMock, Mock, call
import pytest
from mcp.server.fastmcp import FastMCP
from pax8_mcp.tools.checks import register

ID = "12345678-aaaa-bbbb-cccc-123456789012"
ORG = "87654321-aaaa-bbbb-cccc-123456789012"
CASES = [
    ("order", {"order_id": ID}, "/orders", "/orders/" + ID),
    ("invoice", {"invoice_id": ID}, "/invoices", "/invoices/" + ID),
    (
        "company_contact",
        {"company_id": ORG, "contact_id": ID},
        f"/companies/{ORG}/contacts",
        f"/companies/{ORG}/contacts/{ID}",
    ),
    (
        "usage_summary",
        {"subscription_id": ORG, "usage_summary_id": ID},
        f"/subscriptions/{ORG}/usage-summaries",
        "/usage-summaries/" + ID,
    ),
]


@pytest.mark.parametrize("kind,args,path,detail", CASES)
@pytest.mark.parametrize(
    "case", ["ok", "unlisted", "wrong_id", "over", "wrong_page", "invalid", "error", "company"]
)
async def test_verify(kind, args, path, detail, case):
    client = AsyncMock()
    row = {"id": ID, "companyId": ORG, "private": "hidden"}
    page = {"number": 1}
    items = [row]
    data = dict(row)
    if case == "unlisted":
        items = []
    if case == "wrong_id":
        data["id"] = ORG
    if case == "company" and kind != "company_contact":
        data["companyId"] = ID
    if case == "over":
        items *= 11
    if case == "wrong_page":
        page["number"] = 0
    client.get.side_effect = [
        {"content": items, "page": page},
        data if case != "error" else ValueError("hidden"),
    ]
    server = FastMCP()
    register(server, lambda: client)
    if case == "invalid":
        args = {k: "../" for k in args}
    blocks, _ = await server.call_tool("pax8_verify_" + kind, args | {"page": 1})
    out = json.loads(blocks[0].text)
    assert "hidden" not in str(out)
    if case == "ok" or case == "company" and kind == "company_contact":
        assert out == {"verified": True}
        assert client.get.await_args_list == [
            call(path, params={"page": 1, "size": 10}),
            call(detail),
        ]
    else:
        assert "error" in out
    if case == "invalid":
        client.get.assert_not_called()
    if case in {"unlisted", "over", "wrong_page"}:
        assert client.get.await_count == 1
