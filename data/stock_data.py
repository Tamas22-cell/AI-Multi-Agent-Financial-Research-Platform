import os

import yfinance as yf

from data.daily_history import REQUEST_TIMEOUT_SECONDS, select_daily_history


def _get_asset_history(name, ticker):
    primary = name if os.getenv("TWELVE_DATA_API_KEY", "").strip() and name in {"GOOGL", "NVDA", "AAPL"} else None

    def yahoo_history():
        history = yf.Ticker(ticker).history(
            period="3mo", interval="1d", timeout=REQUEST_TIMEOUT_SECONDS
        )
        if history.empty:
            return None
        close = history["Close"].dropna()
        if len(close) < 8:
            return None
        return [{"close": float(value)} for value in close], close.index[-1].isoformat()

    return select_daily_history(primary, yahoo_history, crypto=False)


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
        # Commodity and sector ETF monitoring; these do not alter the
        # broad-equity signal calculations in StockAgent.
        "COPX": "COPX",
        "GLDM": "GLDM",
        "URA": "URA",
        "XLE": "XLE",
        "USO": "USO",
        "SPCX": "SPCX",
    }

    data = {}

    for name, ticker in symbols.items():
        try:
            asset_history = _get_asset_history(name, ticker)
            if not asset_history:
                continue

            bars, source, as_of, freshness = asset_history
            close = [bar["close"] for bar in bars]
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
                "freshness": freshness,
            }
        except Exception:
            continue

    return data
