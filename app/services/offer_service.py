from __future__ import annotations

import asyncio
from decimal import Decimal
from uuid import UUID

from app.domain.models import MarketTick, Offer, OfferState, TakeRequest
from app.domain.policies import should_cancel_for_age, should_cancel_for_drift
from app.services.execution_service import ExecutionService


class OfferService:
    def __init__(self, execution_service: ExecutionService, monitor_interval_seconds: float = 2.0) -> None:
        self.execution_service = execution_service
        self._offers: dict[UUID, Offer] = {}
        self._monitor_tasks: dict[UUID, asyncio.Task] = {}
        self.monitor_interval_seconds = monitor_interval_seconds

    def list_offers(self) -> list[Offer]:
        return list(self._offers.values())

    def get_offer(self, offer_id: UUID) -> Offer:
        return self._offers[offer_id]

    async def create_offer(self, offer: Offer) -> Offer:
        offer.state = OfferState.posting
        self._offers[offer.offer_id] = offer
        response = await self.execution_service.create_offer_order(offer)
        offer.venue_order_id = response["order"]["order_id"]
        offer.state = OfferState.open
        self._start_monitoring(offer.offer_id)
        return offer

    async def take_offer(self, offer_id: UUID, take: TakeRequest) -> dict:
        offer = self.get_offer(offer_id)
        return await self.execution_service.take_offer(offer, take)

    async def cancel_offer(self, offer_id: UUID) -> Offer:
        offer = self.get_offer(offer_id)
        if not offer.venue_order_id:
            offer.state = OfferState.failed
            return offer
        offer.state = OfferState.canceling
        await self.execution_service.cancel_order(offer.venue_order_id)
        offer.state = OfferState.canceled
        self._stop_monitoring(offer.offer_id)
        return offer

    def _start_monitoring(self, offer_id: UUID) -> None:
        self._stop_monitoring(offer_id)
        self._monitor_tasks[offer_id] = asyncio.create_task(self._monitor_offer(offer_id))

    def _stop_monitoring(self, offer_id: UUID) -> None:
        task = self._monitor_tasks.pop(offer_id, None)
        if task and not task.done():
            task.cancel()

    async def _monitor_offer(self, offer_id: UUID) -> None:
        while True:
            offer = self._offers.get(offer_id)
            if offer is None:
                return
            if offer.state not in (OfferState.open, OfferState.partially_filled):
                return
            if not offer.venue_order_id:
                return
            try:
                if should_cancel_for_age(offer):
                    offer.state = OfferState.canceling
                    await self.execution_service.cancel_order(offer.venue_order_id)
                    offer.state = OfferState.canceled
                    offer.cancel_reason = "Auto-canceled: max age exceeded"
                    return

                tick = await self._fetch_market_tick(offer.market_ticker)
                if tick and should_cancel_for_drift(offer, tick):
                    offer.state = OfferState.canceling
                    await self.execution_service.cancel_order(offer.venue_order_id)
                    offer.state = OfferState.canceled
                    offer.cancel_reason = "Auto-canceled: line moved beyond drift threshold"
                    return
            except Exception as exc:
                offer.cancel_reason = f"Monitor warning: {exc}"
            await asyncio.sleep(self.monitor_interval_seconds)

    @staticmethod
    def _first_price(levels: list) -> Decimal | None:
        if not levels:
            return None
        level = levels[0]
        if isinstance(level, dict):
            value = level.get("price_dollars") or level.get("yes_price_dollars") or level.get("price")
            if value is None:
                return None
            return Decimal(str(value))
        if isinstance(level, (list, tuple)) and level:
            raw = level[0]
            value = Decimal(str(raw))
            if value > 1:
                return (value / Decimal("100")).quantize(Decimal("0.0001"))
            return value
        raw_value = Decimal(str(level))
        if raw_value > 1:
            return (raw_value / Decimal("100")).quantize(Decimal("0.0001"))
        return raw_value

    async def _fetch_market_tick(self, market_ticker: str) -> MarketTick | None:
        orderbook = await self.execution_service.rest_client.get_market_orderbook(market_ticker)
        book = orderbook.get("orderbook", orderbook)
        yes_levels = book.get("yes") or book.get("yes_bids") or []
        no_levels = book.get("no") or book.get("no_bids") or []

        yes_bid = self._first_price(yes_levels)
        best_no_bid = self._first_price(no_levels)
        yes_ask = None
        if best_no_bid is not None:
            yes_ask = (Decimal("1.0") - best_no_bid).quantize(Decimal("0.0001"))
        if yes_bid is None and yes_ask is None:
            return None
        return MarketTick(market_ticker=market_ticker, yes_bid_dollars=yes_bid, yes_ask_dollars=yes_ask)
