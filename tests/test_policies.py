from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

from app.domain.models import AutoCancelPolicy, MarketTick, Offer
from app.domain.policies import should_cancel_for_age, should_cancel_for_drift


def sample_offer() -> Offer:
    return Offer(
        maker_user_id=uuid4(),
        market_ticker="TEST-TICKER",
        side="yes",
        action="buy",
        price_dollars=Decimal("0.42"),
        quantity_fp=Decimal("10.00"),
        remaining_quantity_fp=Decimal("10.00"),
        auto_cancel=AutoCancelPolicy(enabled=True, max_drift_ticks=2, max_age_seconds=60),
    )


def test_should_cancel_for_drift_true() -> None:
    offer = sample_offer()
    tick = MarketTick(market_ticker=offer.market_ticker, yes_bid_dollars=Decimal("0.39"))
    assert should_cancel_for_drift(offer, tick) is True


def test_should_cancel_for_age_true() -> None:
    offer = sample_offer()
    offer.created_at = datetime.now(timezone.utc) - timedelta(seconds=120)
    assert should_cancel_for_age(offer) is True
