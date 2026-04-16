from __future__ import annotations

from decimal import Decimal

from app.adapters.kalshi_rest.client import KalshiRestClient
from app.domain.models import Offer, TakeRequest


class ExecutionService:
    def __init__(self, rest_client: KalshiRestClient) -> None:
        self.rest_client = rest_client

    @staticmethod
    def _to_contract_count(value: Decimal) -> int:
        # Current order flow uses whole contracts for broad compatibility.
        return int(value)

    async def create_offer_order(self, offer: Offer) -> dict:
        payload = {
            "ticker": offer.market_ticker,
            "side": offer.side,
            "action": offer.action,
            "yes_price": int(offer.price_dollars * 100),
            "count": self._to_contract_count(offer.quantity_fp),
            "time_in_force": offer.time_in_force,
            "post_only": offer.post_only,
            "client_order_id": str(offer.offer_id),
            "cancel_order_on_pause": True,
        }
        return await self.rest_client.create_order(payload)

    async def take_offer(self, offer: Offer, take: TakeRequest) -> dict:
        payload = {
            "ticker": offer.market_ticker,
            "side": offer.side,
            "action": offer.action,
            "yes_price": int(take.max_price_dollars * 100),
            "count": self._to_contract_count(take.quantity_fp),
            "time_in_force": "immediate_or_cancel" if take.execution_mode.value == "ioc" else "fill_or_kill",
        }
        return await self.rest_client.create_order(payload)

    async def cancel_order(self, order_id: str) -> dict:
        return await self.rest_client.cancel_order(order_id)
