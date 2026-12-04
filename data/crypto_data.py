import os

import yfinance as yf

from data.daily_history import REQUEST_TIMEOUT_SECONDS, select_daily_history


def _get_asset_history(name, ticker):
    primary = f"{name}/USD" if os.getenv("TWELVE_DATA_API_KEY", "").strip() and name in {"BTC", "ETH"} else None

    def yahoo_history():
        history = yf.Ticker(ticker).history(
            period="10d", interval="1d", timeout=REQUEST_TIMEOUT_SECONDS
        )
        if history.empty:
            return None
        history = history.dropna(subset=["Close"])
        if len(history) < 2:
            return None

        volumes = history["Volume"].fillna(0) if "Volume" in history.columns else [0.0] * len(history)
        bars = [
            {"close": float(close), "volume": float(volume)}
            for close, volume in zip(history["Close"], volumes)
        ]
        return bars, history.index[-1].isoformat()

    return select_daily_history(primary, yahoo_history, crypto=True)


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

            bars, source, as_of, freshness = asset_history
            closes = [bar["close"] for bar in bars]
            volumes = [bar["volume"] for bar in bars]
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
                "freshness": freshness,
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
