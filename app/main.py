from __future__ import annotations

import json
import re
from asyncio import gather
from typing import Optional
from urllib.parse import urlparse
from uuid import UUID, uuid4

import httpx
from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from app.adapters.kalshi_rest.client import KalshiRestClient
from app.adapters.kalshi_rest.signer import KalshiSigner
from app.config import settings
from app.domain.models import AutoCancelPolicy, Offer, TakeRequest
from app.services.execution_service import ExecutionService
from app.services.offer_service import OfferService
from app.services.reconciliation_service import ReconciliationService

app = FastAPI(title="Kalshi Stop-Loss Bot")


def _build_services() -> tuple[OfferService, ReconciliationService, KalshiRestClient]:
    if not settings.kalshi_access_key or not settings.kalshi_private_key_pem:
        raise RuntimeError("Set kalshi_access_key and kalshi_private_key_pem in app/config.py")
    signer = KalshiSigner(settings.kalshi_access_key, settings.kalshi_private_key_pem)
    rest_client = KalshiRestClient(settings.kalshi_base_url, signer, settings.request_timeout_seconds)
    execution_service = ExecutionService(rest_client)
    offer_service = OfferService(execution_service)
    reconciliation_service = ReconciliationService(rest_client)
    return offer_service, reconciliation_service, rest_client


class CreateOfferRequest(BaseModel):
    maker_user_id: Optional[UUID] = None
    market_ticker: str
    mechanism: str = "limit_order"
    side: str
    action: str
    price_dollars: str
    quantity_fp: str
    time_in_force: str = "good_till_canceled"
    post_only: bool = True
    auto_cancel: AutoCancelPolicy = AutoCancelPolicy()


class TakeOfferRequest(BaseModel):
    quantity_fp: str
    execution_mode: str
    max_price_dollars: str


offer_service: OfferService | None = None
reconciliation_service: ReconciliationService | None = None
rest_client: KalshiRestClient | None = None


@app.on_event("startup")
def startup() -> None:
    global offer_service, reconciliation_service, rest_client
    offer_service, reconciliation_service, rest_client = _build_services()


def _require_idempotency(idempotency_key: str | None) -> None:
    if not idempotency_key:
        raise HTTPException(status_code=400, detail="Missing Idempotency-Key header")


async def _infer_user_id() -> UUID:
    assert rest_client is not None
    orders_data = await rest_client.get_orders()
    orders = orders_data.get("orders", [])
    for order in orders:
        user_id = order.get("user_id")
        if user_id:
            return UUID(str(user_id))
    raise HTTPException(
        status_code=400,
        detail="Could not infer user id yet. Enter UUID manually or place one trade first.",
    )


@app.get("/", response_class=HTMLResponse)
async def home() -> str:
    return """
<!DOCTYPE html>
<html>
<head>
  <meta charset="UTF-8" />
  <title>Kalshi Bot</title>
  <style>
    body { font-family: Arial, sans-serif; max-width: 960px; margin: 24px auto; padding: 0 16px; background: #f7f8fb; }
    h1, h2 { margin-bottom: 8px; }
    .card { background: white; border: 1px solid #e0e3ea; border-radius: 10px; padding: 14px; margin-bottom: 14px; }
    .row { display: flex; gap: 10px; flex-wrap: wrap; }
    label { display: block; font-size: 13px; color: #333; margin-bottom: 5px; }
    input, select, button, textarea { padding: 8px; border-radius: 6px; border: 1px solid #c5cad6; font-size: 14px; }
    input, select { min-width: 170px; }
    button { background: #1f6feb; color: white; border: none; cursor: pointer; }
    button:hover { background: #1158c7; }
    .muted { color: #586070; font-size: 13px; }
    pre { white-space: pre-wrap; background: #0d1117; color: #c9d1d9; padding: 10px; border-radius: 8px; max-height: 260px; overflow: auto; }
    table { width: 100%; border-collapse: collapse; margin-top: 8px; background: #fff; }
    th, td { border: 1px solid #e0e3ea; padding: 8px; text-align: left; font-size: 13px; }
    th { background: #f3f5fa; }
    .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 8px; }
    .stat { background: #f3f5fa; border: 1px solid #e0e3ea; border-radius: 8px; padding: 10px; }
    .stat .k { font-size: 12px; color: #586070; }
    .stat .v { font-size: 18px; font-weight: 600; margin-top: 4px; }
  </style>
</head>
<body>
  <h1>Kalshi Bot</h1>
  <p class="muted">Start here: test your connection, load markets, place an offer, then track or cancel it.</p>

  <div class="card">
    <h2>1) Check Connection</h2>
    <button onclick="checkHealth()">Run Health Check</button>
    <button onclick="loadMe()">Detect My UUID</button>
    <pre id="healthResult">No check yet.</pre>
  </div>

  <div class="card">
    <h2>2) Browse Markets</h2>
    <div class="row">
      <div><label>Name Search</label><input id="market_search_query" placeholder="Example: Hungarian parliamentary election" /></div>
      <div><label>Status</label><select id="market_search_status"><option value="">all</option><option value="open">open</option><option value="closed">closed</option><option value="settled">settled</option></select></div>
      <div><label>Pages to scan</label><input id="market_search_pages" placeholder="Example: 10" /></div>
    </div>
    <div class="row" style="margin-top:8px;">
      <button onclick="loadMarkets()">Load First Page</button>
      <button onclick="searchMarkets()">Search Deep</button>
    </div>
    <pre id="marketsResult">No markets loaded.</pre>
  </div>

  <div class="card">
    <h2>2b) Resolve Ticker From Kalshi URL</h2>
    <div class="row">
      <div><label>Kalshi URL</label><input id="kalshi_market_url" placeholder="https://kalshi.com/markets/.../.../..." style="min-width:560px;" /></div>
    </div>
    <button onclick="resolveTickerFromUrl()">Resolve Ticker</button>
    <pre id="resolveTickerResult">No URL resolved yet.</pre>
  </div>

  <div class="card">
    <h2>3) Create Offer</h2>
    <div class="row">
      <div><label>Market Ticker</label><input id="market_ticker" placeholder="Example: KXATPCHALLENGERMATCH-26APR12DUCNAP-NAP" /></div>
      <div><label>Your User ID (UUID)</label><input id="maker_user_id" placeholder="Auto-detected if left blank" /></div>
      <div><label>Side</label><select id="side"><option>yes</option><option>no</option></select></div>
      <div><label>Action</label><select id="action"><option>buy</option><option>sell</option></select></div>
      <div><label>Price (0-1)</label><input id="price_dollars" placeholder="Example: 0.74" /></div>
      <div><label>Quantity</label><input id="quantity_fp" placeholder="Example: 1.00" /></div>
    </div>
    <div class="row" style="margin-top: 8px;">
      <div><label>Max Drift Ticks</label><input id="max_drift_ticks" placeholder="Example: 2" /></div>
      <div><label>Max Age Seconds</label><input id="max_age_seconds" placeholder="Example: 900" /></div>
    </div>
    <p class="muted">This submits a maker-style post-only offer.</p>
    <button onclick="createOffer()">Create Offer</button>
    <pre id="createOfferResult">No offer created.</pre>
  </div>

  <div class="card">
    <h2>4) My Current Bets (Live Kalshi)</h2>
    <p class="muted">Important details only: open orders, positions, and recent fills.</p>
    <button onclick="loadCurrentBetsImportant()">Load My Current Bets</button>
    <div id="currentBetsResult" class="muted">No live bets loaded.</div>
    <details style="margin-top:8px;">
      <summary class="muted">Show raw JSON</summary>
      <pre id="currentBetsRaw">No raw data loaded.</pre>
    </details>
  </div>

  <div class="card">
    <h2>5) Active Offers (From This App Session)</h2>
    <button onclick="loadOffers()">Refresh Offers</button>
    <pre id="offersResult">No offers loaded.</pre>
  </div>

  <div class="card">
    <h2>6) Cancel Offer</h2>
    <div class="row">
      <div><label>Offer ID (UUID)</label><input id="cancel_offer_id" /></div>
    </div>
    <button onclick="cancelOffer()">Cancel Offer</button>
    <pre id="cancelResult">No cancellation yet.</pre>
  </div>

  <p class="muted">Power users can still use <a href="/docs">Swagger docs</a>.</p>

  <script>
    function randomIdempotencyKey() {
      return crypto.randomUUID();
    }

    async function checkHealth() {
      const res = await fetch("/v1/health");
      const jsonData = await res.json();
      document.getElementById("healthResult").textContent = JSON.stringify(jsonData, null, 2);
    }

    async function loadMarkets() {
      const res = await fetch("/v1/markets");
      const jsonData = await res.json();
      document.getElementById("marketsResult").textContent = JSON.stringify(jsonData, null, 2);
    }

    async function searchMarkets() {
      const query = document.getElementById("market_search_query").value.trim();
      const status = document.getElementById("market_search_status").value.trim();
      const pagesRaw = document.getElementById("market_search_pages").value.trim();
      const pages = pagesRaw ? parseInt(pagesRaw, 10) : 8;

      const params = new URLSearchParams();
      if (query) params.set("q", query);
      if (status) params.set("status", status);
      params.set("max_pages", String(pages));

      const res = await fetch(`/v1/market-search?${params.toString()}`);
      const jsonData = await res.json();
      document.getElementById("marketsResult").textContent = JSON.stringify(jsonData, null, 2);
    }

    async function resolveTickerFromUrl() {
      const marketUrl = document.getElementById("kalshi_market_url").value.trim();
      if (!marketUrl) {
        document.getElementById("resolveTickerResult").textContent = "Please paste a Kalshi URL.";
        return;
      }
      const params = new URLSearchParams();
      params.set("url", marketUrl);
      const res = await fetch(`/v1/resolve-ticker?${params.toString()}`);
      const jsonData = await res.json();
      document.getElementById("resolveTickerResult").textContent = JSON.stringify(jsonData, null, 2);
      if (jsonData.best_ticker) {
        document.getElementById("market_ticker").value = jsonData.best_ticker;
      }
    }

    async function loadMe() {
      const res = await fetch("/v1/me");
      const jsonData = await res.json();
      if (jsonData.user_id) {
        document.getElementById("maker_user_id").value = jsonData.user_id;
      }
      document.getElementById("healthResult").textContent = JSON.stringify(jsonData, null, 2);
    }

    async function loadOffers() {
      const res = await fetch("/v1/offers");
      const jsonData = await res.json();
      document.getElementById("offersResult").textContent = JSON.stringify(jsonData, null, 2);
    }

    function renderTable(headers, rows) {
      if (!rows.length) return "<p class='muted'>None.</p>";
      const head = `<tr>${headers.map(h => `<th>${h}</th>`).join("")}</tr>`;
      const body = rows.map(row => `<tr>${row.map(cell => `<td>${cell ?? ""}</td>`).join("")}</tr>`).join("");
      return `<table>${head}${body}</table>`;
    }

    async function loadCurrentBetsImportant() {
      const res = await fetch("/v1/bets/important");
      const jsonData = await res.json();
      document.getElementById("currentBetsRaw").textContent = JSON.stringify(jsonData, null, 2);

      const totals = jsonData.totals || {};
      const positions = jsonData.positions || [];
      const openOrders = jsonData.open_orders || [];
      const recentFills = jsonData.recent_fills || [];

      const stats = `
        <div class="grid">
          <div class="stat"><div class="k">Open Orders</div><div class="v">${totals.open_orders ?? 0}</div></div>
          <div class="stat"><div class="k">Open Positions</div><div class="v">${totals.open_positions ?? 0}</div></div>
          <div class="stat"><div class="k">Total Exposure</div><div class="v">$${totals.total_exposure_dollars ?? "0.00"}</div></div>
        </div>
      `;

      const positionsTable = renderTable(
        ["Bet", "Ticker", "Position", "Exposure", "Realized PnL"],
        positions.map(p => [p.market_name, p.ticker, p.position_fp, `$${p.market_exposure_dollars}`, `$${p.realized_pnl_dollars}`])
      );
      const ordersTable = renderTable(
        ["Bet", "Ticker", "Open Order UID", "Side", "Action", "Price", "Qty", "Status", "Cancel"],
        openOrders.map(o => [
          o.market_name,
          o.ticker,
          o.order_id,
          o.side,
          o.action,
          o.yes_price_dollars,
          o.remaining_count_fp,
          o.status,
          o.order_id ? `<button onclick="cancelOpenOrder('${o.order_id}')">Cancel</button>` : ""
        ])
      );
      const fillsTable = renderTable(
        ["Bet", "Ticker", "Side", "Action", "Price", "Count", "Time"],
        recentFills.map(f => [f.market_name, f.ticker, f.side, f.action, f.yes_price_dollars, f.count_fp, f.created_time])
      );

      document.getElementById("currentBetsResult").innerHTML = `
        ${stats}
        <h3>Open Positions</h3>
        ${positionsTable}
        <h3 style="margin-top:10px;">Open Orders</h3>
        ${ordersTable}
        <h3 style="margin-top:10px;">Recent Fills</h3>
        ${fillsTable}
      `;
    }

    async function createOffer() {
      const maxDriftRaw = document.getElementById("max_drift_ticks").value.trim();
      const maxAgeRaw = document.getElementById("max_age_seconds").value.trim();
      const body = {
        market_ticker: document.getElementById("market_ticker").value.trim().toUpperCase(),
        mechanism: "limit_order",
        side: document.getElementById("side").value,
        action: document.getElementById("action").value,
        price_dollars: document.getElementById("price_dollars").value,
        quantity_fp: document.getElementById("quantity_fp").value,
        time_in_force: "good_till_canceled",
        post_only: true,
        auto_cancel: {
          enabled: true,
          max_drift_ticks: maxDriftRaw ? parseInt(maxDriftRaw, 10) : 2,
          max_age_seconds: maxAgeRaw ? parseInt(maxAgeRaw, 10) : 900
        }
      };
      const makerUserId = document.getElementById("maker_user_id").value.trim();
      if (makerUserId) {
        body.maker_user_id = makerUserId;
      }
      const res = await fetch("/v1/offers", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Idempotency-Key": randomIdempotencyKey()
        },
        body: JSON.stringify(body)
      });
      const jsonData = await res.json();
      if (jsonData.offer_id) {
        document.getElementById("cancel_offer_id").value = jsonData.offer_id;
      }
      document.getElementById("createOfferResult").textContent = JSON.stringify(jsonData, null, 2);
    }

    async function cancelOffer() {
      const offerId = document.getElementById("cancel_offer_id").value.trim();
      if (!offerId) {
        document.getElementById("cancelResult").textContent = "Please enter an offer id.";
        return;
      }
      const res = await fetch(`/v1/offers/${offerId}/cancel`, {
        method: "POST",
        headers: { "Idempotency-Key": randomIdempotencyKey() }
      });
      const jsonData = await res.json();
      document.getElementById("cancelResult").textContent = JSON.stringify(jsonData, null, 2);
    }

    async function cancelOpenOrder(orderId) {
      if (!orderId) return;
      const res = await fetch(`/v1/orders/${orderId}/cancel`, {
        method: "POST",
        headers: { "Idempotency-Key": randomIdempotencyKey() }
      });
      const jsonData = await res.json();
      document.getElementById("cancelResult").textContent = JSON.stringify(jsonData, null, 2);
      await loadCurrentBetsImportant();
    }
  </script>
</body>
</html>
"""


@app.get("/v1/health")
async def health() -> dict:
    ready = bool(settings.kalshi_access_key and settings.kalshi_private_key_pem)
    return {
        "status": "ok",
        "credentials_loaded": ready,
        "base_url": settings.kalshi_base_url,
        "ws_url": settings.kalshi_ws_url,
    }


@app.get("/v1/me")
async def me() -> dict:
    inferred = await _infer_user_id()
    return {"user_id": str(inferred)}


@app.get("/v1/markets")
async def list_markets() -> dict:
    assert rest_client is not None
    return await rest_client.get_markets()


@app.get("/v1/markets/{market_ticker}")
async def get_market(market_ticker: str) -> dict:
    assert rest_client is not None
    return await rest_client.get_market(market_ticker.upper())


@app.get("/v1/market-search")
async def search_markets(
    q: str = Query(default=""),
    status: str = Query(default=""),
    max_pages: int = Query(default=8, ge=1, le=30),
) -> dict:
    assert rest_client is not None

    cursor: str | None = None
    pages_scanned = 0
    all_matches: list[dict] = []
    needle = q.strip().lower()

    while pages_scanned < max_pages:
        page = await rest_client.get_markets_page(cursor=cursor, status=status or None)
        markets = page.get("markets", [])
        pages_scanned += 1

        for m in markets:
            hay = " ".join(
                [
                    str(m.get("title", "")),
                    str(m.get("yes_sub_title", "")),
                    str(m.get("no_sub_title", "")),
                    str(m.get("ticker", "")),
                ]
            ).lower()
            if not needle or needle in hay:
                all_matches.append(
                    {
                        "ticker": m.get("ticker"),
                        "title": m.get("title"),
                        "yes_sub_title": m.get("yes_sub_title"),
                        "no_sub_title": m.get("no_sub_title"),
                        "status": m.get("status"),
                    }
                )

        cursor = page.get("cursor")
        if not cursor:
            break

    return {
        "query": q,
        "status_filter": status or "all",
        "pages_scanned": pages_scanned,
        "matches_count": len(all_matches),
        "matches": all_matches[:300],
    }


@app.get("/v1/resolve-ticker")
async def resolve_ticker(url: str = Query(..., min_length=8), max_pages: int = Query(default=20, ge=1, le=40)) -> dict:
    assert rest_client is not None

    parsed = urlparse(url)
    raw_path_parts = [part for part in parsed.path.split("/") if part]
    parts_lower = [part.lower() for part in raw_path_parts]
    slug_candidates = set(parts_lower)

    if raw_path_parts:
        slug_candidates.add(raw_path_parts[-1].upper())
        slug_candidates.add(raw_path_parts[-1].lower())

    # Collect useful words from URL path for fuzzy title matching.
    word_tokens = set(re.findall(r"[a-z0-9]+", "-".join(parts_lower)))
    word_tokens = {w for w in word_tokens if len(w) >= 3}

    cursor: str | None = None
    pages_scanned = 0
    candidates: list[dict] = []

    while pages_scanned < max_pages:
        page = await rest_client.get_markets_page(cursor=cursor)
        markets = page.get("markets", [])
        pages_scanned += 1
        for market in markets:
            ticker = str(market.get("ticker", ""))
            title = str(market.get("title", ""))
            yes_sub = str(market.get("yes_sub_title", ""))
            no_sub = str(market.get("no_sub_title", ""))
            hay = f"{ticker} {title} {yes_sub} {no_sub}".lower()

            score = 0
            for slug in slug_candidates:
                if slug and slug in hay:
                    score += 5
            overlap = sum(1 for tok in word_tokens if tok in hay)
            score += overlap

            if score > 0:
                candidates.append(
                    {
                        "score": score,
                        "ticker": ticker,
                        "title": title,
                        "status": market.get("status"),
                    }
                )

        cursor = page.get("cursor")
        if not cursor:
            break

    candidates.sort(key=lambda x: x["score"], reverse=True)
    best = candidates[0]["ticker"] if candidates else None

    return {
        "input_url": url,
        "pages_scanned": pages_scanned,
        "best_ticker": best,
        "candidates_count": len(candidates),
        "candidates": candidates[:15],
        "hint": "If no candidates appear, the URL may be a non-tradeable page slug; use browser Network to find market_ticker.",
    }


@app.post("/v1/offers")
async def create_offer(req: CreateOfferRequest, idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")) -> dict:
    _require_idempotency(idempotency_key)
    assert offer_service is not None
    maker_user_id = req.maker_user_id or await _infer_user_id()
    offer = Offer(
        offer_id=uuid4(),
        maker_user_id=maker_user_id,
        market_ticker=req.market_ticker.upper(),
        mechanism=req.mechanism,
        side=req.side,
        action=req.action,
        price_dollars=req.price_dollars,
        quantity_fp=req.quantity_fp,
        remaining_quantity_fp=req.quantity_fp,
        time_in_force=req.time_in_force,
        post_only=req.post_only,
        auto_cancel=req.auto_cancel,
    )
    try:
        created = await offer_service.create_offer(offer)
    except httpx.HTTPStatusError as exc:
        detail: dict[str, str | int] = {
            "source": "kalshi",
            "status_code": exc.response.status_code,
            "path": str(exc.request.url),
            "message": "Kalshi rejected the order",
            "kalshi_response": exc.response.text,
        }
        raise HTTPException(status_code=400, detail=detail) from exc
    return {"offer_id": str(created.offer_id), "state": created.state, "venue_order_id": created.venue_order_id}


@app.get("/v1/offers")
async def list_offers() -> dict:
    assert offer_service is not None
    offers = [json.loads(offer.model_dump_json()) for offer in offer_service.list_offers()]
    return {"offers": offers}


@app.post("/v1/offers/{offer_id}/take")
async def take_offer(offer_id: UUID, req: TakeOfferRequest, idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")) -> dict:
    _require_idempotency(idempotency_key)
    assert offer_service is not None
    take = TakeRequest(
        quantity_fp=req.quantity_fp,
        execution_mode=req.execution_mode,
        max_price_dollars=req.max_price_dollars,
    )
    response = await offer_service.take_offer(offer_id, take)
    return {"take_id": str(uuid4()), "state": "submitted", "venue_response": response}


@app.post("/v1/offers/{offer_id}/cancel")
async def cancel_offer(offer_id: UUID, idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")) -> dict:
    _require_idempotency(idempotency_key)
    assert offer_service is not None
    offer = await offer_service.cancel_offer(offer_id)
    return {"offer_id": str(offer.offer_id), "state": offer.state, "remaining_quantity_fp": str(offer.remaining_quantity_fp)}


@app.post("/v1/orders/{order_id}/cancel")
async def cancel_order_by_order_id(order_id: str, idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")) -> dict:
    _require_idempotency(idempotency_key)
    assert rest_client is not None
    try:
        response = await rest_client.cancel_order(order_id)
    except httpx.HTTPStatusError as exc:
        detail: dict[str, str | int] = {
            "source": "kalshi",
            "status_code": exc.response.status_code,
            "path": str(exc.request.url),
            "message": "Kalshi rejected order cancel",
            "kalshi_response": exc.response.text,
        }
        raise HTTPException(status_code=400, detail=detail) from exc
    return {"order_id": order_id, "status": "cancel_requested", "venue_response": response}


@app.get("/v1/reconcile/snapshot")
async def reconciliation_snapshot() -> dict:
    assert reconciliation_service is not None
    return await reconciliation_service.snapshot()


@app.get("/v1/bets/current")
async def current_bets() -> dict:
    assert reconciliation_service is not None
    return await reconciliation_service.current_bets()


@app.get("/v1/bets/important")
async def current_bets_important() -> dict:
    assert reconciliation_service is not None
    assert rest_client is not None
    data = await reconciliation_service.current_bets()

    orders = data.get("orders", {}).get("orders", [])
    positions = data.get("positions", {}).get("market_positions", [])
    fills = data.get("fills", {}).get("fills", [])

    open_orders = [
        o
        for o in orders
        if str(o.get("status", "")).lower() in {"resting", "open", "partially_filled", "pending"}
    ]
    recent_fills = fills[:10]

    tickers = {
        *[p.get("ticker") for p in positions if p.get("ticker")],
        *[o.get("ticker") for o in open_orders if o.get("ticker")],
        *[f.get("ticker") for f in recent_fills if f.get("ticker")],
    }

    async def _market_name_for_ticker(ticker: str) -> tuple[str, str]:
        try:
            market = await rest_client.get_market(ticker)
            market_obj = market.get("market", market)
            title = market_obj.get("title") or market_obj.get("ticker") or ticker
            yes_sub = market_obj.get("yes_sub_title") or market_obj.get("yes_subtitle")
            no_sub = market_obj.get("no_sub_title") or market_obj.get("no_subtitle")
            side_text = " / ".join([x for x in [yes_sub, no_sub] if x])
            if side_text:
                return ticker, f"{title} ({side_text})"
            return ticker, str(title)
        except Exception:
            return ticker, ticker

    name_pairs = await gather(*[_market_name_for_ticker(t) for t in tickers])
    market_names = {ticker: name for ticker, name in name_pairs}

    total_exposure = 0.0
    for p in positions:
        try:
            total_exposure += float(p.get("market_exposure_dollars", 0) or 0)
        except (TypeError, ValueError):
            pass

    return {
        "totals": {
            "open_orders": len(open_orders),
            "open_positions": len(positions),
            "total_exposure_dollars": f"{total_exposure:.2f}",
        },
        "positions": [
            {
                "ticker": p.get("ticker"),
                "market_name": market_names.get(p.get("ticker"), p.get("ticker")),
                "position_fp": p.get("position_fp"),
                "market_exposure_dollars": p.get("market_exposure_dollars"),
                "realized_pnl_dollars": p.get("realized_pnl_dollars"),
            }
            for p in positions
        ],
        "open_orders": [
            {
                "ticker": o.get("ticker"),
                "market_name": market_names.get(o.get("ticker"), o.get("ticker")),
                "order_id": o.get("order_id"),
                "side": o.get("side"),
                "action": o.get("action"),
                "yes_price_dollars": o.get("yes_price_dollars"),
                "remaining_count_fp": o.get("remaining_count_fp"),
                "status": o.get("status"),
            }
            for o in open_orders
        ],
        "recent_fills": [
            {
                "ticker": f.get("ticker"),
                "market_name": market_names.get(f.get("ticker"), f.get("ticker")),
                "side": f.get("side"),
                "action": f.get("action"),
                "yes_price_dollars": f.get("yes_price_dollars"),
                "count_fp": f.get("count_fp"),
                "created_time": f.get("created_time"),
            }
            for f in recent_fills
        ],
    }
