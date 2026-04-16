from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Optional
from uuid import UUID, uuid4

from pydantic import BaseModel, Field


class OfferState(str, Enum):
    draft = "draft"
    posting = "posting"
    open = "open"
    partially_filled = "partially_filled"
    filled = "filled"
    canceling = "canceling"
    canceled = "canceled"
    failed = "failed"


class ExecutionMode(str, Enum):
    ioc = "ioc"
    fok = "fok"
    rfq_accept = "rfq_accept"


class AutoCancelPolicy(BaseModel):
    enabled: bool = True
    max_drift_ticks: int = 2
    max_age_seconds: int = 900


class Offer(BaseModel):
    offer_id: UUID = Field(default_factory=uuid4)
    maker_user_id: UUID
    market_ticker: str
    mechanism: str = "limit_order"
    side: str
    action: str
    price_dollars: Decimal
    quantity_fp: Decimal
    remaining_quantity_fp: Decimal
    time_in_force: str = "good_till_canceled"
    post_only: bool = True
    auto_cancel: AutoCancelPolicy = Field(default_factory=AutoCancelPolicy)
    state: OfferState = OfferState.draft
    venue_order_id: Optional[str] = None
    cancel_reason: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class TakeRequest(BaseModel):
    quantity_fp: Decimal
    execution_mode: ExecutionMode
    max_price_dollars: Decimal


class MarketTick(BaseModel):
    market_ticker: str
    yes_bid_dollars: Optional[Decimal] = None
    yes_ask_dollars: Optional[Decimal] = None
    price_dollars: Optional[Decimal] = None
    ts: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
