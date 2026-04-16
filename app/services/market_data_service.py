from __future__ import annotations

from app.domain.models import MarketTick


class MarketDataService:
    def __init__(self) -> None:
        self._ticks: dict[str, MarketTick] = {}

    def update_tick(self, tick: MarketTick) -> None:
        self._ticks[tick.market_ticker] = tick

    def get_tick(self, market_ticker: str) -> MarketTick | None:
        return self._ticks.get(market_ticker)
