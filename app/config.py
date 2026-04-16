import os

from pydantic import BaseModel


def _load_dotenv(path: str = ".env") -> None:
    if not os.path.exists(path):
        return
    with open(path, "r", encoding="utf-8") as file:
        lines = file.read().splitlines()

    i = 0
    while i < len(lines):
        line = lines[i].strip()
        i += 1
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if key == "KALSHI_PRIVATE_KEY_PEM" and "BEGIN" in value:
            pem_lines = [value]
            while i < len(lines):
                next_line = lines[i]
                if next_line.startswith("KALSHI_") and "=" in next_line:
                    break
                pem_lines.append(next_line)
                i += 1
            value = "\n".join(pem_lines)
        os.environ.setdefault(key, value)


_load_dotenv()


class Settings(BaseModel):
    kalshi_base_url: str = os.getenv("KALSHI_BASE_URL", "https://api.elections.kalshi.com/trade-api/v2")
    kalshi_ws_url: str = os.getenv("KALSHI_WS_URL", "wss://api.elections.kalshi.com/trade-api/ws/v2")
    kalshi_access_key: str = os.getenv("KALSHI_ACCESS_KEY", "")
    kalshi_private_key_pem: str = os.getenv("KALSHI_PRIVATE_KEY_PEM", "").replace("\\n", "\n")
    request_timeout_seconds: float = 10.0


settings = Settings()
