from __future__ import annotations

import json
from collections.abc import Awaitable, Callable

import websockets


MessageHandler = Callable[[dict], Awaitable[None]]


class KalshiWsClient:
    def __init__(self, ws_url: str, auth_headers: dict[str, str]) -> None:
        self.ws_url = ws_url
        self.auth_headers = auth_headers

    async def run(self, channels: list[str], on_message: MessageHandler) -> None:
        async with websockets.connect(self.ws_url, additional_headers=self.auth_headers) as websocket:
            await websocket.send(
                json.dumps({"cmd": "subscribe", "params": {"channels": channels}})
            )
            async for raw in websocket:
                message = json.loads(raw)
                await on_message(message)
