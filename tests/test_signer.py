from __future__ import annotations

from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives import serialization

from app.adapters.kalshi_rest.signer import KalshiSigner


def generate_private_key_pem() -> str:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")


def test_canonical_path_strips_query_params() -> None:
    path = KalshiSigner.canonical_path("/trade-api/v2/portfolio/orders?limit=5")
    assert path == "/trade-api/v2/portfolio/orders"


def test_headers_include_expected_keys() -> None:
    signer = KalshiSigner("test-key", generate_private_key_pem())
    headers = signer.headers("POST", "/trade-api/v2/portfolio/orders?foo=bar")
    assert headers["KALSHI-ACCESS-KEY"] == "test-key"
    assert "KALSHI-ACCESS-TIMESTAMP" in headers
    assert "KALSHI-ACCESS-SIGNATURE" in headers
