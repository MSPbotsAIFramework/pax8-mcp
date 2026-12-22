import asyncio
import re
from typing import Any

import httpx

DEFAULT_BASE_URL = "https://api.pax8.com/v1"
DEFAULT_AUTH_HEADER = "X-Pax8-Token"


class Pax8Error(Exception):
    def __init__(self, status_code: int, message: str):
        self.status_code = status_code
        self.message = message
        super().__init__(f"Pax8 API error {status_code}: {message}")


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
        async with httpx.AsyncClient() as client:
            resp = await client.put(
                f"{self._base_url}{path}",
                headers=self._headers(),
                json=self._clean_params(json_body),
            )
            self._raise_for_status(resp)
            return resp.json() if resp.status_code != 204 else None

    def _raise_for_status(self, resp: httpx.Response) -> None:
        if resp.status_code >= 400:
            try:
                detail = resp.json()
            except Exception:
                detail = resp.text
            raise Pax8Error(resp.status_code, str(detail))


class GeneratedClient:
    """Adapter for the spec-generated tools (tools/generated.py): one generic request.

    Generated paths are complete from the API root (for example /v1/companies, /v2/quotes), so the
    root is the configured base URL without its trailing /vN segment. Only GET is retried (429, 5xx,
    network); every other method is sent exactly once so a write can never run twice.
    """

    def __init__(self, client: Pax8Client) -> None:
        self._client = client
        self._root = re.sub(r"/v\d+$", "", client._base_url)  # noqa: SLF001 - same package

    async def request(self, method: str, path: str, *, params=None, json_body=None, headers=None, **_unused: Any) -> Any:
        if not path.startswith("/"):
            raise Pax8Error(400, "Invalid path")
        hdrs = {**self._client._headers(), **(headers or {})}  # noqa: SLF001
        query = {k: v for k, v in (params or {}).items() if v is not None}
        attempts = 3 if method == "GET" else 1
        for attempt in range(attempts):
            try:
                async with httpx.AsyncClient(timeout=30) as http:
                    resp = await http.request(method, f"{self._root}{path}", headers=hdrs, params=query, json=json_body)
            except httpx.HTTPError:
                if attempt + 1 < attempts:
                    await asyncio.sleep(0.5 * (attempt + 1))
                    continue
                raise
            if resp.status_code in (429, 500, 502, 503, 504) and attempt + 1 < attempts:
                await asyncio.sleep(0.5 * (attempt + 1))
                continue
            break
        if resp.status_code >= 400:
            try:
                detail = resp.json()
            except Exception:
                detail = resp.text
            raise Pax8Error(resp.status_code, str(detail)[:400])
        if resp.status_code == 204 or not resp.content.strip():
            return None
        if "json" not in resp.headers.get("content-type", "json").lower():
            return {"content_type": resp.headers.get("content-type", ""), "bytes": len(resp.content), "note": "non-JSON body omitted"}
        try:
            return resp.json()
        except ValueError:
            return {"raw_response": resp.text[:2000]}
