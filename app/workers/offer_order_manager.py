from __future__ import annotations

from decimal import Decimal

from app.domain.models import MarketTick, Offer, OfferState
from app.domain.policies import should_cancel_for_age, should_cancel_for_drift
from app.services.execution_service import ExecutionService


class OfferOrderManager:
    def __init__(self, execution_service: ExecutionService) -> None:
        self.execution_service = execution_service

    async def start(self, offer: Offer) -> Offer:
        offer.state = OfferState.posting
        response = await self.execution_service.create_offer_order(offer)
        offer.venue_order_id = response["order"]["order_id"]
        offer.state = OfferState.open
        return offer

    async def on_market_tick(self, offer: Offer, tick: MarketTick) -> Offer:
        if offer.state not in (OfferState.open, OfferState.partially_filled):
            return offer
        if should_cancel_for_drift(offer, tick) or should_cancel_for_age(offer):
            if offer.venue_order_id:
                offer.state = OfferState.canceling
                await self.execution_service.cancel_order(offer.venue_order_id)
                offer.state = OfferState.canceled
        return offer

    def on_fill(self, offer: Offer, fill_count: float) -> Offer:
        remaining = offer.remaining_quantity_fp - Decimal(str(fill_count))
        offer.remaining_quantity_fp = max(Decimal("0"), remaining)
        if offer.remaining_quantity_fp == Decimal("0"):
            offer.state = OfferState.filled
        else:
            offer.state = OfferState.partially_filled
        return offer
