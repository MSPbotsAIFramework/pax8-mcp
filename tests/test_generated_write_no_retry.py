"""A generated write is sent exactly once, even on 5xx or 429; a GET retries; paths resolve from the API root."""
import httpx
import pytest

from pax8_mcp.api_client import GeneratedClient, Pax8Client, Pax8Error


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    async def fast(*a, **k):
        return None
    monkeypatch.setattr("asyncio.sleep", fast)


@pytest.mark.parametrize("status", [429, 500, 503])
async def test_write_not_retried(monkeypatch, status):
    calls = []

    async def send(self, request, **kw):
        calls.append(request)
        return httpx.Response(status, json={"e": 1}, request=request)

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    gc = GeneratedClient(Pax8Client("t", "https://api.pax8.com/v1"))
    with pytest.raises(Pax8Error):
        await gc.request("POST", "/v1/orders", json_body={"a": 1})
    assert len(calls) == 1
    assert str(calls[0].url) == "https://api.pax8.com/v1/orders"


async def test_get_retried_and_root_paths(monkeypatch):
    calls = []

    async def send(self, request, **kw):
        calls.append(request)
        return httpx.Response(503 if len(calls) == 1 else 200, json={"ok": 1}, request=request)

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    gc = GeneratedClient(Pax8Client("t", "https://api.pax8.com/v1"))
    assert await gc.request("GET", "/v2/quotes", params={"page": 1}) == {"ok": 1}
    assert len(calls) == 2 and calls[-1].url.path == "/v2/quotes" and calls[-1].headers["authorization"] == "Bearer t"


async def test_non_json_body_is_summarised(monkeypatch):
    async def send(self, request, **kw):
        return httpx.Response(200, content=b"%PDF-1", headers={"content-type": "application/pdf"}, request=request)

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    gc = GeneratedClient(Pax8Client("t", "https://api.pax8.com/v1"))
    assert (await gc.request("GET", "/v2/quote-attachments/x", params={"download": "true"}))["bytes"] == 6


def test_slim_redacts_webhook_secrets():
    from pax8_mcp.tools.generated import slim

    out = slim({"sharedSecret": {"credential": "abc"}, "authorization": "Bearer x", "name": "n",
                "items": [{"client_secret": "s", "id": 1}]})
    assert out["sharedSecret"] == "[redacted]" or out["sharedSecret"] == {"credential": "[redacted]"}
    assert out["authorization"] == "[redacted]" and out["name"] == "n"
    assert out["items"] == [{"client_secret": "[redacted]", "id": 1}]
