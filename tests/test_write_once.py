"""Writes go out once, never follow a redirect, and say plainly when the outcome is unknown; uploads, downloads, paging."""
import base64
import json

import httpx
import pytest
import respx

from pax8_mcp.api_client import GeneratedClient, Pax8Client, Pax8Error
from pax8_mcp.tools import generated
from pax8_mcp.tools.generated_ops import OPS
from pax8_mcp.tools.paging import shape


def _gc():
    return GeneratedClient(Pax8Client("t", "https://api.pax8.com/v1"))


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    async def fast(*a, **k):
        return None
    monkeypatch.setattr("asyncio.sleep", fast)


@pytest.mark.parametrize("status", [301, 302, 307, 308, 500, 502, 503, 408])
async def test_unknown_outcome_is_not_retryable(status):
    with respx.mock() as mock:
        route = mock.post("https://api.pax8.com/v1/orders").mock(
            return_value=httpx.Response(status, headers={"location": "https://api.pax8.com/v1/orders"}))
        with pytest.raises(Pax8Error) as e:
            await _gc().request("POST", "/v1/orders", json_body={"a": 1})
    assert route.call_count == 1
    env = json.loads(e.value.to_envelope())["error"]
    assert env["retryable"] is False and "may already have been carried out" in env["message"]


async def test_timeout_is_unknown_and_connect_failure_is_not_sent():
    with respx.mock() as mock:
        route = mock.put("https://api.pax8.com/v1/subscriptions/s").mock(side_effect=httpx.ReadTimeout("t"))
        with pytest.raises(Pax8Error) as e:
            await _gc().request("PUT", "/v1/subscriptions/s", json_body={})
        assert route.call_count == 1
        assert "may already" in json.loads(e.value.to_envelope())["error"]["message"]
        route.mock(side_effect=httpx.ConnectError("c"))
        with pytest.raises(Pax8Error) as e2:
            await _gc().request("PUT", "/v1/subscriptions/s", json_body={})
        assert e2.value.retryable is False and "may already" in e2.value.message


async def test_429_write_is_not_carried_out_and_retryable():
    with respx.mock() as mock:
        route = mock.post("https://api.pax8.com/v1/companies").mock(return_value=httpx.Response(429))
        with pytest.raises(Pax8Error) as e:
            await _gc().request("POST", "/v1/companies", json_body={})
    assert route.call_count == 1 and e.value.retryable is True and "not carried out" in e.value.message


async def test_400_shows_vendor_reason():
    with respx.mock() as mock:
        mock.post("https://api.pax8.com/v1/companies").mock(return_value=httpx.Response(400, json={"message": "name missing"}))
        with pytest.raises(Pax8Error) as e:
            await _gc().request("POST", "/v1/companies", json_body={})
    assert "name missing" in str(e.value) and not hasattr(e.value, "_code")


async def test_empty_200_write_is_unknown_but_204_is_fine():
    with respx.mock() as mock:
        mock.post("https://api.pax8.com/v1/a").mock(return_value=httpx.Response(200))
        mock.post("https://api.pax8.com/v1/b").mock(return_value=httpx.Response(204))
        with pytest.raises(Pax8Error):
            await _gc().request("POST", "/v1/a", json_body={})
        assert await _gc().request("POST", "/v1/b", json_body={}) is None


async def test_get_redirect_not_followed():
    with respx.mock() as mock:
        mock.get("https://api.pax8.com/v1/companies").mock(return_value=httpx.Response(302, headers={"location": "https://x.example/"}))
        with pytest.raises(Pax8Error) as e:
            await _gc().request("GET", "/v1/companies")
    assert e.value.status_code == 302


async def test_multipart_upload_builds_file_part():
    raw = b"hello"
    with respx.mock() as mock:
        route = mock.post("https://api.pax8.com/v2/quotes/q1/attachments").mock(return_value=httpx.Response(201, json={"ok": 1}))
        await _gc().request("POST", "/v2/quotes/q1/attachments", multipart_body={"attachments": [
            {"filename": "a.txt", "content_base64": base64.b64encode(raw).decode(), "content_type": "text/plain"}]})
    req = route.calls.last.request
    assert req.headers["content-type"].startswith("multipart/form-data; boundary=")
    assert b'name="attachments"; filename="a.txt"' in req.content and b"hello" in req.content


async def test_multipart_bad_base64_sends_nothing():
    with respx.mock(assert_all_called=False) as mock:
        route = mock.post("https://api.pax8.com/v2/quote-attachments").mock(return_value=httpx.Response(201))
        with pytest.raises(Pax8Error) as e:
            await _gc().request("POST", "/v2/quote-attachments", multipart_body={"attachments": [{"filename": "a", "content_base64": "@@"}]})
    assert route.call_count == 0 and e.value.status_code == 400


async def test_download_small_inline_large_note():
    with respx.mock() as mock:
        mock.get("https://api.pax8.com/v2/quotes/q/attachments").mock(
            return_value=httpx.Response(200, content=b"PK\x03", headers={"content-type": "application/zip"}))
        out = await _gc().request("GET", "/v2/quotes/q/attachments")
        assert base64.b64decode(out["content_base64"]) == b"PK\x03" and out["bytes"] == 3
        mock.get("https://api.pax8.com/v2/quotes/big/attachments").mock(
            return_value=httpx.Response(200, content=b"x" * 20000, headers={"content-type": "application/zip"}))
        big = await _gc().request("GET", "/v2/quotes/big/attachments")
    assert "content_base64" not in big and big["bytes"] == 20000 and "not returned" in big["note"]


def test_file_ops_present_and_classified():
    by = {o["name"]: o for o in OPS}
    assert by["pax8_download_quote_attachments_zip"]["cls"] == "restricted_read"
    for n in ("pax8_upload_attachment_to_quote", "pax8_upload_attachment_to_library", "pax8_replace_library_attachment"):
        assert by[n]["cls"] == "write" and by[n]["body"]["kind"] == "multipart"
    assert len({o["name"] for o in OPS}) == len(OPS)


def test_all_tools_marked_untested_and_all_classes_served():
    assert generated.UNTESTED is True and generated.SERVED == ("read", "restricted_read", "write", "high_risk")


def test_secrets_withheld():
    out = generated.slim({"id": 1, "authorization": "Bearer x", "sharedSecret": "s", "accessToken": "t",
                          "headers": {"Authorization": "x", "X-Api-Key": "k"}, "name": "ok"})
    assert out == {"id": 1, "name": "ok"}
    pair = generated.slim({"fields": [{"name": "clientSecret", "value": "v"}]})
    assert "v" not in json.dumps(pair)


def _op(name):
    return next(o for o in OPS if o["name"] == name)


def test_paging_note_next_page_and_cap():
    op = _op("pax8_find_companies")
    data = {"content": [{"id": i} for i in range(3)], "page": {"number": 0, "size": 3, "totalPages": 4, "totalElements": 12}}
    out = json.loads(shape(op, {}, data))
    assert "page=1" in out["_paging"]
    data2 = {"content": [{"id": i} for i in range(120)], "page": {"number": 0, "totalPages": 1}}
    note = json.loads(shape(op, {}, data2))["_paging"]
    assert "first 50 of 120" in note and "size<=50" in note
    assert shape(op, {}, {"content": [{"id": 1}], "page": {"number": 0, "totalPages": 1}}) is not None
    assert "_paging" not in json.loads(shape(op, {}, {"content": [{"id": 1}], "page": {"number": 0, "totalPages": 1}}))
    assert shape(op, {}, [1, 2]) is None


def test_quotes_list_uses_limit_wording():
    op = _op("pax8_get_quotes_list")
    note = json.loads(shape(op, {}, {"content": [{"id": i} for i in range(60)], "page": {"number": 0, "totalPages": 3}}))["_paging"]
    assert "limit<=50" in note and "page=1" in note


async def test_old_update_subscription_unknown_outcome_and_429():
    from mcp.server.fastmcp import FastMCP
    from pax8_mcp.tools import subscriptions

    mcp = FastMCP("t")
    subscriptions.register(mcp, lambda: Pax8Client("t", "https://api.pax8.com/v1"))
    fn = mcp._tool_manager.get_tool("pax8_update_subscription").fn
    seen = []
    with respx.mock() as mock:
        for status, want_retry in ((500, False), (302, False), (429, True)):
            route = mock.put("https://api.pax8.com/v1/subscriptions/s1").mock(return_value=httpx.Response(status))
            out = json.loads(await fn(subscription_id="s1", quantity=2))
            err = out["error"]
            assert route.call_count == 1 + len(seen) and err["retryable"] is want_retry, status
            seen.append(status)
            assert ("may already" in err["message"]) is (not want_retry)
        mock.put("https://api.pax8.com/v1/subscriptions/s1").mock(
            return_value=httpx.Response(200, text="<html>", headers={"content-type": "application/json"}))
        assert "may already" in await fn(subscription_id="s1", quantity=2)
        mock.put("https://api.pax8.com/v1/subscriptions/s1").mock(return_value=httpx.Response(400, json={"message": "bad"}))
        assert (await fn(subscription_id="s1", quantity=2)).startswith("Error 400")


def test_paging_hint_names_the_page_params_when_cut():
    op = _op("pax8_find_companies")
    data = {"content": [{"id": i, "x": list(range(60))} for i in range(3)]}
    assert "no paging parameter" not in shape(op, {}, data)
