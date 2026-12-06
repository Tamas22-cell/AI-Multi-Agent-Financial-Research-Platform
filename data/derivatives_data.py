"""Fetch crypto derivatives metrics from Bybit V5 public linear markets."""

from datetime import datetime, timezone

import requests


BYBIT_BASE_URL = "https://api.bybit.com"
SOURCE_NAME = "Bybit V5 public linear API"
SYMBOLS = ("BTCUSDT", "ETHUSDT")


def _safe_get(path, params):
    response = requests.get(
        f"{BYBIT_BASE_URL}{path}",
        params=params,
        timeout=(5, 15),
        headers={"Accept": "application/json", "User-Agent": "MultiAgentFinancialResearch/1.0"},
    )
    response.raise_for_status()
    payload = response.json()
    if payload.get("retCode") != 0:
        raise RuntimeError(
            f"Bybit API error {payload.get('retCode')}: "
            f"{payload.get('retMsg', 'unknown error')}"
        )
    return payload.get("result", {})


def _change_pct(values, key):
    points = []
    for item in values:
        try:
            points.append((int(item["timestamp"]), float(item[key])))
        except (KeyError, TypeError, ValueError):
            continue
    points.sort()
    if len(points) < 25 or any(
        current[0] - previous[0] != 3_600_000
        for previous, current in zip(points, points[1:])
    ):
        raise RuntimeError("Incomplete Bybit hourly open-interest history")
    latest = points[-1][1]
    previous = points[-2][1]
    oldest = points[-25][1]
    if previous <= 0 or oldest <= 0:
        raise RuntimeError("Invalid Bybit open-interest baseline")
    return round((latest - previous) / previous * 100, 2), round((latest - oldest) / oldest * 100, 2)


def _funding_history_stats(history):
    rates = []
    for item in history:
        try:
            rates.append(
                (int(item["fundingRateTimestamp"]), float(item["fundingRate"]) * 100)
            )
        except (KeyError, TypeError, ValueError):
            continue
    rates.sort()
    if not rates:
        raise RuntimeError("Bybit returned no funding history")
    average = sum(rate for _, rate in rates) / len(rates)
    first, latest = rates[0][1], rates[-1][1]
    trend = "rising" if latest > first else "falling" if latest < first else "neutral"
    return round(average, 4), trend


def _get_symbol_data(symbol):
    ticker_result = _safe_get(
        "/v5/market/tickers", {"category": "linear", "symbol": symbol}
    )
    tickers = ticker_result.get("list", [])
    if not tickers:
        raise RuntimeError(f"Bybit returned no linear-market ticker for {symbol}")
    ticker = tickers[0]

    try:
        mark_price = float(ticker["markPrice"])
        funding_rate = float(ticker["fundingRate"]) * 100
        open_interest = float(ticker["openInterest"])
    except (KeyError, TypeError, ValueError) as error:
        raise RuntimeError(f"Bybit ticker is missing required {symbol} fields") from error

    oi_notional = float(ticker.get("openInterestValue") or open_interest * mark_price)

    funding_result = _safe_get(
        "/v5/market/funding/history",
        {"category": "linear", "symbol": symbol, "limit": 8},
    )
    avg_history, funding_trend = _funding_history_stats(
        funding_result.get("list", [])
    )

    oi_result = _safe_get(
        "/v5/market/open-interest",
        {
            "category": "linear",
            "symbol": symbol,
            "intervalTime": "1h",
            "limit": 25,
        },
    )
    oi_history = oi_result.get("list", [])
    oi_1h, oi_24h = _change_pct(oi_history, "openInterest")

    return {
        "symbol": symbol,
        "mark_price": round(mark_price, 2),
        "funding_rate_pct": round(funding_rate, 4),
        "avg_funding_8_periods_pct": avg_history,
        "funding_trend": funding_trend,
        "open_interest": round(open_interest, 2),
        "open_interest_notional": round(oi_notional, 2),
        "oi_change_1h_pct": oi_1h,
        "oi_change_24h_pct": oi_24h,
        "source": SOURCE_NAME,
        "as_of": datetime.now(timezone.utc).isoformat(),
    }


def get_derivatives_data():
    try:
        data = {symbol: _get_symbol_data(symbol) for symbol in SYMBOLS}
        data["summary"] = {
            "avg_funding_rate_pct": round(
                sum(item["funding_rate_pct"] for item in data.values()) / len(data), 4
            ),
            "avg_funding_8_periods_pct": round(
                sum(item["avg_funding_8_periods_pct"] for item in data.values())
                / len(data),
                4,
            ),
            "avg_oi_change_1h_pct": round(
                sum(item["oi_change_1h_pct"] for item in data.values()) / len(data), 2
            ),
            "avg_oi_change_24h_pct": round(
                sum(item["oi_change_24h_pct"] for item in data.values()) / len(data), 2
            ),
            "total_open_interest_notional": round(
                sum(item["open_interest_notional"] for item in data.values()), 2
            ),
            "source": SOURCE_NAME,
            "as_of": datetime.now(timezone.utc).isoformat(),
        }
        return data
    except Exception as error:
        return {"error": f"Bybit derivatives unavailable: {error}"}
