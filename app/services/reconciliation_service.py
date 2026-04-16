from __future__ import annotations

from app.adapters.kalshi_rest.client import KalshiRestClient


class ReconciliationService:
    def __init__(self, rest_client: KalshiRestClient) -> None:
        self.rest_client = rest_client

    async def snapshot(self) -> dict:
        orders = await self.rest_client.get_orders()
        fills = await self.rest_client.get_fills()
        return {"orders": orders, "fills": fills}

    async def current_bets(self) -> dict:
        orders = await self.rest_client.get_orders()
        positions = await self.rest_client.get_positions()
        fills = await self.rest_client.get_fills()
        return {"orders": orders, "positions": positions, "fills": fills}
