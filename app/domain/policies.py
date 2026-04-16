from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from app.domain.models import MarketTick, Offer


TICK_SIZE = Decimal("0.01")


def should_cancel_for_drift(offer: Offer, tick: MarketTick) -> bool:
    if not offer.auto_cancel.enabled:
        return False

    if offer.side == "yes" and offer.action == "buy" and tick.yes_bid_dollars is not None:
        diff = offer.price_dollars - tick.yes_bid_dollars
    elif offer.side == "yes" and offer.action == "sell" and tick.yes_ask_dollars is not None:
        diff = tick.yes_ask_dollars - offer.price_dollars
    else:
        return False

    return diff > (Decimal(offer.auto_cancel.max_drift_ticks) * TICK_SIZE)


def should_cancel_for_age(offer: Offer) -> bool:
    if not offer.auto_cancel.enabled:
        return False

    age_seconds = (datetime.now(timezone.utc) - offer.created_at).total_seconds()
    return age_seconds > offer.auto_cancel.max_age_seconds
