import yfinance as yf


def get_macro_data():
    symbols = {
        "DXY": "DX-Y.NYB",
        "US10Y": "^TNX",
        "SP500": "^GSPC",
        "NASDAQ": "^IXIC",
    }

    data = {}

    for name, ticker in symbols.items():
        try:
            history = yf.Ticker(ticker).history(
                period="3mo",
                interval="1d",
            )

            if history.empty or len(history) < 8:
                continue

            close = history["Close"].dropna()

            if len(close) < 8:
                continue

            last_close = float(close.iloc[-1])
            prev_close = float(close.iloc[-2])
            close_7d = float(close.iloc[-8])

            change_1d = (
                (last_close - prev_close)
                / prev_close
            ) * 100

            change_7d = (
                (last_close - close_7d)
                / close_7d
            ) * 100

            data[name] = {
                "price": round(last_close, 4),
                "change_pct": round(change_1d, 2),
                "change_7d_pct": round(change_7d, 2),
                "source": "Yahoo Finance",
                "as_of": close.index[-1].isoformat(),
            }

        except Exception:
            continue

    return data
