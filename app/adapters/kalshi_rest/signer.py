from __future__ import annotations

import base64
import time
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding


class KalshiSigner:
    def __init__(self, access_key_id: str, private_key_pem: str) -> None:
        self.access_key_id = access_key_id
        self.private_key = serialization.load_pem_private_key(
            private_key_pem.encode("utf-8"), password=None
        )

    @staticmethod
    def canonical_path(path_or_url: str) -> str:
        parts = urlsplit(path_or_url)
        path = parts.path or path_or_url
        if not path.startswith("/"):
            path = f"/{path}"
        return path

    def sign_message(self, message: str) -> str:
        signature = self.private_key.sign(
            message.encode("utf-8"),
            padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.DIGEST_LENGTH),
            hashes.SHA256(),
        )
        return base64.b64encode(signature).decode("utf-8")

    def headers(self, method: str, path_or_url: str) -> dict[str, str]:
        ts_ms = str(int(time.time() * 1000))
        path_no_query = self.canonical_path(path_or_url)
        message = f"{ts_ms}{method.upper()}{path_no_query}"
        signature = self.sign_message(message)
        return {
            "KALSHI-ACCESS-KEY": self.access_key_id,
            "KALSHI-ACCESS-TIMESTAMP": ts_ms,
            "KALSHI-ACCESS-SIGNATURE": signature,
        }
