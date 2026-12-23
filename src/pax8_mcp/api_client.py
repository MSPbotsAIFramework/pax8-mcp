import asyncio
import base64
import binascii
import json
import re
from typing import Any

import httpx

DEFAULT_BASE_URL = "https://api.pax8.com/v1"
DEFAULT_AUTH_HEADER = "X-Pax8-Token"


class Pax8Error(Exception):
    """`refused` is set by the generated-tool client: True when Pax8 did not carry the change out, False when it may have.
    A write whose outcome is unknown answers itself (to_envelope) and is never retryable."""

    def __init__(self, status_code: int, message: str, *, refused: bool | None = None, retryable: bool | None = None,
                 unknown: bool = False):
        self.status_code = status_code
        self.message = message
        if refused is not None:
            self.refused = refused
            self.write = True  # the client worded it itself: generated tools use to_envelope as is
        if retryable is not None:
            self.retryable = retryable
        if unknown:
            self._code = "upstream_error"
        super().__init__(message if unknown else f"Pax8 API error {status_code}: {message}")

    def _env_code(self) -> str:
        if getattr(self, "refused", None) is True and getattr(self, "retryable", None) is True:
            return "rate_limited" if self.status_code == 429 else "not_sent"
        return "upstream_error"

    def to_envelope(self) -> str:
        err = {"code": self._env_code(), "message": self.message[:400], "retryable": getattr(self, "retryable", False) is True}
        if self.status_code:
            err["http_status"] = self.status_code
        return json.dumps({"error": err}, ensure_ascii=False)


class Pax8Client:
    """Async httpx client wrapping the Pax8 REST API.

    Accepts a raw access token and sends it as a Bearer token
    in the Authorization header on every API request.
    """

    def __init__(
        self,
        api_token: str,
        base_url: str = DEFAULT_BASE_URL,
        auth_header: str = DEFAULT_AUTH_HEADER,
    ):
        self._token = api_token
        self._base_url = base_url.rstrip("/")

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._token}",
            "Content-Type": "application/json",
        }

    def _clean_params(self, params: dict | None) -> dict:
        if not params:
            return {}
        return {k: v for k, v in params.items() if v is not None}

    async def get(self, path: str, params: dict | None = None) -> Any:
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                f"{self._base_url}{path}",
                headers=self._headers(),
                params=self._clean_params(params),
            )
            self._raise_for_status(resp)
            return resp.json() if resp.status_code != 204 else None

    async def put(self, path: str, json_body: dict | None = None) -> Any:
        """Sent once through the write-once client: no redirect, no retry, unknown outcomes say so."""
        gc = GeneratedClient(self)
        prefix = self._base_url[len(gc._root):]  # noqa: SLF001 - same package; e.g. "/v1"
        result = await gc.request("PUT", f"{prefix}{path}", json_body=self._clean_params(json_body))
        if isinstance(result, dict) and (set(result) == {"raw_response"} or {"content_type", "bytes"} <= set(result)):
            raise _unknown(200, "Pax8 answered HTTP 200 with a body that is not JSON")
        return result

    def _raise_for_status(self, resp: httpx.Response) -> None:
        if resp.status_code >= 400:
            try:
                detail = resp.json()
            except Exception:
                detail = resp.text
            raise Pax8Error(resp.status_code, str(detail))


_DOWNLOAD_MAX = 15000  # bytes returned inline as base64; a tool answer is capped at about 24000 characters


def _unknown(status: int, what: str) -> Pax8Error:
    return Pax8Error(
        status,
        f"Result unknown: {what}. The change may already have been carried out. "
        "Check in Pax8 first; do not send it again before that.",
        refused=False, retryable=False, unknown=True)


def _files(body: dict) -> tuple[list, dict]:
    """Multipart body -> httpx `files` list and plain form data. A file is {filename, content_base64, content_type}."""
    files: list = []
    data: dict = {}
    for field, value in body.items():
        for item in value if isinstance(value, list) else [value]:
            if isinstance(item, dict) and "content_base64" in item:
                try:
                    raw = base64.b64decode(str(item["content_base64"]), validate=True)
                except (binascii.Error, ValueError):
                    raise Pax8Error(400, f"{field}: content_base64 is not valid base64", refused=True) from None
                name = str(item.get("filename") or "file")
                files.append((field, (name, raw, str(item.get("content_type") or "application/octet-stream"))))
            elif item is not None:
                files.append((field, (None, item if isinstance(item, str) else json.dumps(item))))  # text part, still multipart
    return files, data


class GeneratedClient:
    """Adapter for the spec-generated tools (tools/generated.py): one generic request.

    Generated paths are complete from the API root (for example /v1/companies, /v2/quotes), so the
    root is the configured base URL without its trailing /vN segment. Only GET is retried (429, 5xx,
    network); every other method is sent exactly once and never follows a redirect, so a write can
    never run twice. A write whose outcome is unclear (timeout, dropped connection, 5xx, 3xx, empty
    200) says so and is not retryable; a 429 says nothing was carried out.
    """

    def __init__(self, client: Pax8Client) -> None:
        self._client = client
        self._root = re.sub(r"/v\d+$", "", client._base_url)  # noqa: SLF001 - same package

    async def request(self, method: str, path: str, *, params=None, json_body=None, headers=None,
                      multipart_body: dict | None = None, **_unused: Any) -> Any:
        if not path.startswith("/"):
            raise Pax8Error(400, "Invalid path")
        write = method != "GET"
        hdrs = {**self._client._headers(), **(headers or {})}  # noqa: SLF001
        files = data = None
        if multipart_body is not None:
            files, data = _files(multipart_body)
            hdrs.pop("Content-Type", None)  # httpx sets the multipart boundary
        if path == "/v1/token":  # the token endpoint is unauthenticated: do not send the stored credential to it
            hdrs.pop("Authorization", None)
        query = {k: v for k, v in (params or {}).items() if v is not None}
        attempts = 1 if write else 3
        resp = None
        for attempt in range(attempts):
            try:
                async with httpx.AsyncClient(timeout=30, follow_redirects=False) as http:
                    resp = await http.request(method, f"{self._root}{path}", headers=hdrs, params=query,
                                              json=json_body if multipart_body is None else None,
                                              files=files or None, data=data or None)
            except httpx.HTTPError as exc:
                if attempt + 1 < attempts:
                    await asyncio.sleep(0.5 * (attempt + 1))
                    continue
                if not write:
                    raise
                # even a failed connect may have reached Pax8 through a proxy: treat every network failure as unknown
                raise _unknown(0, "Pax8 did not answer") from exc
            if resp.status_code in (429, 500, 502, 503, 504) and attempt + 1 < attempts:
                await asyncio.sleep(0.5 * (attempt + 1))
                continue
            break
        status = resp.status_code
        if write and (300 <= status < 400 or status >= 500 or status == 408):
            raise _unknown(status, f"Pax8 answered HTTP {status}")
        if status == 429 and write:
            raise Pax8Error(429, "Pax8 is rate limiting this account. The change was not carried out. "
                                 "Wait a moment and send it again.", refused=True, retryable=True)
        if 300 <= status < 400:
            raise Pax8Error(status, "Pax8 answered with a redirect, which is not followed", refused=True)
        if status >= 400:
            try:
                detail = resp.json()
            except Exception:
                detail = resp.text
            raise Pax8Error(status, str(detail)[:400])
        if status == 204 or not resp.content.strip():
            if write and status == 200:
                raise _unknown(200, "Pax8 answered HTTP 200 with no content")
            return None
        if "json" not in resp.headers.get("content-type", "json").lower():
            out = {"content_type": resp.headers.get("content-type", ""), "bytes": len(resp.content)}
            if len(resp.content) <= _DOWNLOAD_MAX:
                out["content_base64"] = base64.b64encode(resp.content).decode()
            else:
                out["note"] = f"File is larger than {_DOWNLOAD_MAX} bytes and is not returned; download it from Pax8."
            return out
        try:
            return resp.json()
        except ValueError:
            return {"raw_response": resp.text[:2000]}
