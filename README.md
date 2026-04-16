# Kalshi Stop-Loss Bot

This project implements a Kalshi-compatible bot scaffold based on the specification in your PDF:

- Maker offer posting with `post_only` support
- Taker "take offer" flow with IOC/FOK semantics
- Auto-cancel policy on market drift and age
- Kalshi auth signing with RSA-PSS + canonical path handling
- Event-driven order manager designed for cancel-vs-fill races
- FastAPI endpoints for markets/offers/takes/streaming-ready orchestration

## Quick Start

1. Create and activate a virtual environment.
2. Copy `.env.example` to `.env` and set your real credentials.
3. Install dependencies:
   - `pip install -r requirements.txt`
4. Run API:
   - `uvicorn app.main:app --reload`
5. Run tests:
   - `pytest -q`

## Project Layout

- `app/domain`: typed entities and auto-cancel policy logic
- `app/adapters/kalshi_rest`: request signing and REST wrappers
- `app/adapters/kalshi_ws`: websocket client skeleton
- `app/services`: orchestration services
- `app/workers`: actor-style offer order manager
- `app/main.py`: frontend-facing API contract
- `tests`: unit tests for critical correctness logic

## Notes

- This is a production-oriented scaffold, not a fully deployed exchange system.
- You still need to provide real Kalshi credentials and persistence (Postgres/Redis) for production use.
- Never commit real keys. Keep credentials in environment variables only.
