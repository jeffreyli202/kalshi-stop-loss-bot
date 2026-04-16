from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

import httpx

from app.adapters.kalshi_rest.signer import KalshiSigner


class KalshiRestClient:
    def __init__(self, base_url: str, signer: KalshiSigner, timeout: float = 10.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.signer = signer
        self.timeout = timeout
        self.base_path = urlsplit(self.base_url).path.rstrip("/")

    def _signed_path(self, path: str) -> str:
        if not path.startswith("/"):
            path = f"/{path}"
        if self.base_path:
            return f"{self.base_path}{path}"
        return path

    async def _request(
        self,
        method: str,
        path: str,
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        headers = self.signer.headers(method, self._signed_path(path))
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.request(method=method, url=url, headers=headers, json=json_body, params=params)
            response.raise_for_status()
            return response.json()

    async def get_markets(self) -> dict[str, Any]:
        return await self._request("GET", "/markets")

    async def get_markets_page(self, cursor: str | None = None, status: str | None = None) -> dict[str, Any]:
        params: dict[str, Any] = {}
        if cursor:
            params["cursor"] = cursor
        if status:
            params["status"] = status
        return await self._request("GET", "/markets", params=params)

    async def get_market(self, ticker: str) -> dict[str, Any]:
        return await self._request("GET", f"/markets/{ticker}")

    async def get_market_orderbook(self, ticker: str) -> dict[str, Any]:
        return await self._request("GET", f"/markets/{ticker}/orderbook")

    async def create_order(self, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._request("POST", "/portfolio/orders", json_body=payload)

    async def cancel_order(self, order_id: str) -> dict[str, Any]:
        return await self._request("DELETE", f"/portfolio/orders/{order_id}")

    async def amend_order(self, order_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._request("POST", f"/portfolio/orders/{order_id}/amend", json_body=payload)

    async def get_orders(self) -> dict[str, Any]:
        return await self._request("GET", "/portfolio/orders")

    async def get_fills(self) -> dict[str, Any]:
        return await self._request("GET", "/portfolio/fills")

    async def get_positions(self) -> dict[str, Any]:
        return await self._request("GET", "/portfolio/positions")
