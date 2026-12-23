"""The access-token tool returns a token in plain text; nothing else may, and nothing leaks into errors."""
import json

import httpx
import pytest
import respx

from pax8_mcp.tools import generated as G
from tests.test_generated import _app, _names, _text, _get_tool, _ann_get

NAME = "pax8_create_access_token"
BODY = {"client_id": "cid", "client_secret": "SECRET-VALUE", "audience": "https://api.pax8.com", "grant_type": "client_credentials"}


async def test_listed_with_secret_wording_and_gate():
    app = _app()
    assert NAME in await _names(app)
    tool = await _get_tool(app, NAME)
    assert tool.description.startswith("Returns a password / secret in plain text")
    assert tool.meta["requiresExplicitGrant"] is True
    assert _ann_get(tool, "readOnlyHint") is False and _ann_get(tool, "destructiveHint") is True  # class high_risk (secret-returning)
    with respx.mock(assert_all_called=False) as mock:
        route = mock.post("https://api.pax8.com/v1/token").mock(return_value=httpx.Response(200, json={"access_token": "T"}))
        assert "unauthorized" in _text(await _app(grant=None).call_tool(NAME, {"body": BODY}))
        assert route.call_count == 0


async def test_token_only_in_this_answer():
    app = _app()
    with respx.mock() as mock:
        mock.post("https://api.pax8.com/v1/token").mock(return_value=httpx.Response(
            200, json={"access_token": "TOKEN-1", "expires_in": 86400, "token_type": "Bearer"}))
        out = json.loads(_text(await app.call_tool(NAME, {"body": BODY})))
    assert out["access_token"] == "TOKEN-1"
    # any other tool withholds the same field
    other = next(o for o in G.OPS if o["name"] == "pax8_find_companies")
    assert other["name"] not in G.SECRET_TOOLS
    with respx.mock() as mock:
        mock.get("https://api.pax8.com/v1/companies").mock(return_value=httpx.Response(
            200, json={"content": [{"id": "1", "access_token": "TOKEN-2", "name": "n"}]}))
        text = _text(await app.call_tool("pax8_find_companies", {}))
    assert "TOKEN-2" not in text and "access_token" not in text


@pytest.mark.parametrize("status,unknown", [(500, True), (302, True), (429, False), (401, False)])
async def test_errors_do_not_echo_the_secret(status, unknown):
    app = _app()
    with respx.mock() as mock:
        route = mock.post("https://api.pax8.com/v1/token").mock(return_value=httpx.Response(status, json={"error": "nope"}))
        text = _text(await app.call_tool(NAME, {"body": BODY}))
    assert route.call_count == 1 and "SECRET-VALUE" not in text
    if unknown:
        assert "may already" in text and '"retryable":false' in text.replace(" ", "")
    if status == 429:
        assert "Nothing was changed" in text or "not carried out" in text.lower()


async def test_non_json_200_is_unknown():
    app = _app()
    with respx.mock() as mock:
        mock.post("https://api.pax8.com/v1/token").mock(return_value=httpx.Response(200, text="<html>", headers={"content-type": "application/json"}))
        text = _text(await app.call_tool(NAME, {"body": BODY}))
    assert "may already" in text


async def test_long_token_arrives_whole_and_no_credential_is_sent():
    app = _app()
    with respx.mock() as mock:
        route = mock.post("https://api.pax8.com/v1/token").mock(return_value=httpx.Response(200, json={"access_token": "a" * 2000}))
        out = json.loads(_text(await app.call_tool(NAME, {"body": BODY})))
    assert out["access_token"] == "a" * 2000
    assert "authorization" not in route.calls.last.request.headers


async def test_write_answered_with_html_is_unknown():
    app = _app()
    with respx.mock() as mock:
        mock.delete(url__regex=r"https://api.pax8.com/v1/.*").mock(return_value=httpx.Response(200, text="<html>", headers={"content-type": "text/html"}))
        text = _text(await app.call_tool("pax8_cancel_subscription", {"subscription_id": "s"}))
    assert "may already" in text


async def test_connect_failure_on_a_write_is_unknown_and_not_retryable():
    app = _app()
    with respx.mock() as mock:
        mock.delete(url__regex=r"https://api.pax8.com/v1/.*").mock(side_effect=httpx.ConnectError("x"))
        err = json.loads(_text(await app.call_tool("pax8_cancel_subscription", {"subscription_id": "s"})))["error"]
    assert err["retryable"] is False and "may already" in err["message"]


async def test_long_token_returned_whole():
    app = _app()
    tok = "T" * 3000
    with respx.mock() as mock:
        mock.post("https://api.pax8.com/v1/token").mock(return_value=httpx.Response(200, json={"access_token": tok}))
        out = json.loads(_text(await app.call_tool(NAME, {"body": BODY})))
    assert out["access_token"] == tok


async def test_webhook_query_cannot_name_withheld_field():
    app = _app()
    with respx.mock() as mock:
        route = mock.get(url__regex=r"https://api.pax8.com/.*webhooks.*").mock(return_value=httpx.Response(200, json={"content": []}))
        for args in ({"sort": "authorization:asc"}, {"query": "authorization:Bearer abc"}, {"query": "sharedSecret:x"}):
            out = json.loads(_text(await app.call_tool("pax8_webhooks_query", args)))
            assert out["error"]["code"] == "invalid_argument"
        assert not route.called
        await app.call_tool("pax8_webhooks_query", {"sort": "url:asc"})
        assert route.called
