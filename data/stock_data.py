import os

import yfinance as yf

from data.twelvedata_provider import get_daily_history


def _get_asset_history(name, ticker):
    use_twelve_data = (
        bool(os.getenv("TWELVE_DATA_API_KEY"))
        and name in {"GOOGL", "NVDA", "AAPL"}
    )

    if use_twelve_data:
        try:
            provider_data = get_daily_history(name, outputsize=8)
            if provider_data:
                bars = provider_data["bars"]
                return (
                    [bar["close"] for bar in bars],
                    provider_data["source"],
                    bars[-1]["datetime"],
                )
        except Exception:
            # Keep the existing Yahoo Finance path available as a fallback.
            pass

    history = yf.Ticker(ticker).history(period="3mo", interval="1d")
    if history.empty:
        return None

    close = history["Close"].dropna()
    closes = [float(value) for value in close.tolist()]
    as_of = close.index[-1].isoformat()
    source = "Yahoo Finance fallback" if use_twelve_data else "Yahoo Finance"
    return closes, source, as_of


def get_stock_data():
    symbols = {
        "SPY": "SPY",
        "QQQ": "QQQ",
        "DIA": "DIA",
        "IWM": "IWM",
        "GOOGL": "GOOGL",
        "NVDA": "NVDA",
        "AAPL": "AAPL",
        "MSFT": "MSFT",
    }

    data = {}

    for name, ticker in symbols.items():
        try:
            asset_history = _get_asset_history(name, ticker)
            if not asset_history:
                continue

            close, source, as_of = asset_history
            if len(close) < 8:
                continue

            last_close = close[-1]
            prev_close = close[-2]
            close_7d = close[-8]
            if prev_close <= 0 or close_7d <= 0:
                continue

            change_1d = ((last_close - prev_close) / prev_close) * 100
            change_7d = ((last_close - close_7d) / close_7d) * 100

            data[name] = {
                "price": round(last_close, 2),
                "change_pct": round(change_1d, 2),
                "change_7d_pct": round(change_7d, 2),
                "source": source,
                "as_of": as_of,
            }
        except Exception:
            continue

    return data
