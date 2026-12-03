import os

import yfinance as yf

from data.twelvedata_provider import get_daily_history


def _get_asset_history(name, ticker):
    use_twelve_data = (
        bool(os.getenv("TWELVE_DATA_API_KEY"))
        and name in {"BTC", "ETH"}
    )

    if use_twelve_data:
        try:
            provider_data = get_daily_history(f"{name}/USD", outputsize=8)
            if provider_data:
                bars = provider_data["bars"]
                return (
                    [bar["close"] for bar in bars],
                    [bar["volume"] for bar in bars],
                    provider_data["source"],
                    bars[-1]["datetime"],
                )
        except Exception:
            # Keep the existing Yahoo Finance path available as a fallback.
            pass

    history = yf.Ticker(ticker).history(period="10d", interval="1d")
    if history.empty:
        return None

    history = history.dropna(subset=["Close"])
    closes = [float(value) for value in history["Close"].tolist()]
    volumes = (
        [float(value or 0) for value in history["Volume"].fillna(0).tolist()]
        if "Volume" in history.columns
        else [0.0] * len(closes)
    )
    as_of = history.index[-1].isoformat()
    source = "Yahoo Finance fallback" if use_twelve_data else "Yahoo Finance"
    return closes, volumes, source, as_of


def get_crypto_data():
    symbols = {
        "BTC": "BTC-USD",
        "ETH": "ETH-USD",
        "SOL": "SOL-USD",
    }

    data = {}

    for name, ticker in symbols.items():
        try:
            asset_history = _get_asset_history(name, ticker)
            if not asset_history:
                continue

            closes, volumes, source, as_of = asset_history
            if len(closes) < 2:
                continue

            last_close = closes[-1]
            prev_close = closes[-2]
            change_1d = ((last_close - prev_close) / prev_close) * 100

            change_7d = 0.0
            if len(closes) >= 8:
                close_7d_ago = closes[-8]
                change_7d = ((last_close - close_7d_ago) / close_7d_ago) * 100

            latest_volume = volumes[-1] if volumes else 0.0
            volume_window = volumes[-7:]
            avg_volume = sum(volume_window) / len(volume_window) if volume_window else 0.0
            volume_ratio = latest_volume / avg_volume if avg_volume > 0 else 1.0

            data[name] = {
                "price": round(last_close, 2),
                "change_pct": round(change_1d, 2),
                "change_7d_pct": round(change_7d, 2),
                "latest_volume": round(latest_volume, 2),
                "avg_volume_7d": round(avg_volume, 2),
                "volume_ratio": round(volume_ratio, 2),
                "source": source,
                "as_of": as_of,
            }
        except Exception:
            continue

    if "BTC" in data and "ETH" in data:
        btc_7d = float(data["BTC"].get("change_7d_pct", 0.0))
        eth_7d = float(data["ETH"].get("change_7d_pct", 0.0))
        data["RELATIVE_STRENGTH"] = {
            "btc_vs_eth_7d": round(btc_7d - eth_7d, 2)
        }

    return data
