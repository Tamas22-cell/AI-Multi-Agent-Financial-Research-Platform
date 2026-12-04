"""Small, dependency-free Twelve Data adapter for daily market bars."""

import json
import os
from datetime import datetime
from math import isfinite
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


BASE_URL = "https://api.twelvedata.com/time_series"
SUPPORTED_SYMBOLS = {
    "BTC/USD",
    "ETH/USD",
    "GOOGL",
    "NVDA",
    "AAPL",
}


class TwelveDataError(RuntimeError):
    """Raised when Twelve Data cannot provide a valid daily history."""


def get_daily_history(symbol, outputsize=8):
    """Return chronological daily bars, or None when no API key is configured."""
    api_key = os.getenv("TWELVE_DATA_API_KEY", "").strip()
    if not api_key:
        return None

    normalized_symbol = str(symbol).strip().upper()
    if normalized_symbol not in SUPPORTED_SYMBOLS:
        raise TwelveDataError(f"Unsupported Twelve Data symbol: {normalized_symbol}")

    params = urlencode({
        "symbol": normalized_symbol,
        "interval": "1day",
        "outputsize": max(2, min(int(outputsize), 100)),
        "format": "JSON",
    })
    request = Request(
        f"{BASE_URL}?{params}",
        headers={
            "Authorization": f"apikey {api_key}",
            "Accept": "application/json",
            "User-Agent": "AI-Multi-Agent-Financial-Research-Platform/1.0",
        },
    )

    try:
        with urlopen(request, timeout=10) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, OSError, ValueError) as error:
        raise TwelveDataError("Twelve Data request failed") from error

    if not isinstance(payload, dict) or payload.get("status") == "error":
        message = payload.get("message", "Provider returned an error") if isinstance(payload, dict) else "Invalid response"
        raise TwelveDataError(f"Twelve Data: {message}")

    values = payload.get("values")
    if not isinstance(values, list) or len(values) < 2:
        raise TwelveDataError("Twelve Data returned fewer than two daily bars")

    bars = []
    for value in reversed(values):
        try:
            close = float(value["close"])
            volume = float(value.get("volume") or 0)
            timestamp = str(value["datetime"])
            datetime.fromisoformat(timestamp)
        except (KeyError, TypeError, ValueError) as error:
            raise TwelveDataError("Twelve Data returned an invalid daily bar") from error
        if not isfinite(close) or close <= 0 or not isfinite(volume) or volume < 0:
            raise TwelveDataError("Twelve Data returned out-of-range market values")
        bars.append({
            "datetime": timestamp,
            "close": close,
            "volume": volume,
        })

    bars.sort(key=lambda bar: bar["datetime"])
    metadata = payload.get("meta")
    return {
        "symbol": normalized_symbol,
        "currency": metadata.get("currency", "USD") if isinstance(metadata, dict) else "USD",
        "source": "Twelve Data",
        "bars": bars,
    }
