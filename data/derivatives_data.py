"""Fetch public crypto derivatives metrics with a Bybit fallback for blocked Binance egress."""

from datetime import datetime, timezone

import requests


BINANCE_BASE_URL = "https://fapi.binance.com"
BINANCE_FUTURES_DATA_URL = f"{BINANCE_BASE_URL}/futures/data"
BYBIT_BASE_URL = "https://api.bybit.com"
BINANCE_SOURCE = "Binance Futures API"
BYBIT_SOURCE = "Bybit V5 public linear API"
SYMBOLS = ("BTCUSDT", "ETHUSDT")


def _safe_get(url, params=None):
    response = requests.get(url, params=params, timeout=(5, 15))
    response.raise_for_status()
    return response.json()


def _as_of(timestamp_ms):
    if timestamp_ms is None:
        return None
    try:
        return datetime.fromtimestamp(
            float(timestamp_ms) / 1000, tz=timezone.utc
        ).isoformat()
    except (TypeError, ValueError, OSError):
        return None


def _bybit_get(path, params):
    payload = _safe_get(f"{BYBIT_BASE_URL}{path}", params=params)
    if payload.get("retCode") != 0:
        raise RuntimeError(
            f"Bybit API error {payload.get('retCode')}: {payload.get('retMsg', 'unknown error')}"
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
    if len(points) < 2:
        return 0.0, 0.0
    latest = points[-1][1]
    previous = points[-2][1]
    oldest = points[0][1]
    one_hour = ((latest - previous) / previous * 100) if previous else 0.0
    one_day = ((latest - oldest) / oldest * 100) if oldest else 0.0
    return round(one_hour, 2), round(one_day, 2)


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
        return 0.0, "neutral"
    avg = sum(rate for _, rate in rates) / len(rates)
    first, latest = rates[0][1], rates[-1][1]
    trend = "rising" if latest > first else "falling" if latest < first else "neutral"
    return round(avg, 4), trend


def _get_binance_symbol_data(symbol):
    funding = _safe_get(
        f"{BINANCE_BASE_URL}/fapi/v1/premiumIndex", {"symbol": symbol}
    )
    oi = _safe_get(
        f"{BINANCE_BASE_URL}/fapi/v1/openInterest", {"symbol": symbol}
    )
    mark_price = float(funding["markPrice"])
    open_interest = float(oi["openInterest"])

    oi_history = _safe_get(
        f"{BINANCE_FUTURES_DATA_URL}/openInterestHist",
        {"symbol": symbol, "period": "1h", "limit": 25},
    )
    oi_1h, oi_24h = _change_pct(
        [
            {"timestamp": item.get("timestamp"), "oi": item.get("sumOpenInterest")}
            for item in (oi_history or [])
        ],
        "oi",
    )
    funding_history = _safe_get(
        f"{BINANCE_BASE_URL}/fapi/v1/fundingRate",
        {"symbol": symbol, "limit": 8},
    )
    history = [
        {"fundingRateTimestamp": item.get("fundingTime"), "fundingRate": item.get("fundingRate")}
        for item in (funding_history or [])
    ]
    avg_history, trend = _funding_history_stats(history)

    return {
        "symbol": symbol,
        "mark_price": round(mark_price, 2),
        "funding_rate_pct": round(float(funding["lastFundingRate"]) * 100, 4),
        "avg_funding_8_periods_pct": avg_history,
        "funding_trend": trend,
        "open_interest": round(open_interest, 2),
        "open_interest_notional": round(open_interest * mark_price, 2),
        "oi_change_1h_pct": oi_1h,
        "oi_change_24h_pct": oi_24h,
        "source": BINANCE_SOURCE,
        "as_of": _as_of(funding.get("time")),
    }


def _get_bybit_symbol_data(symbol):
    ticker_result = _bybit_get(
        "/v5/market/tickers", {"category": "linear", "symbol": symbol}
    )
    tickers = ticker_result.get("list", [])
    if not tickers:
        raise RuntimeError(f"Bybit returned no ticker for {symbol}")
    ticker = tickers[0]
    mark_price = float(ticker["markPrice"])
    open_interest = float(ticker["openInterest"])
    oi_notional = float(ticker.get("openInterestValue") or open_interest * mark_price)

    funding_result = _bybit_get(
        "/v5/market/funding/history",
        {"category": "linear", "symbol": symbol, "limit": 8},
    )
    funding_history = funding_result.get("list", [])
    avg_history, trend = _funding_history_stats(funding_history)

    oi_result = _bybit_get(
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
        "funding_rate_pct": round(float(ticker["fundingRate"]) * 100, 4),
        "avg_funding_8_periods_pct": avg_history,
        "funding_trend": trend,
        "open_interest": round(open_interest, 2),
        "open_interest_notional": round(oi_notional, 2),
        "oi_change_1h_pct": oi_1h,
        "oi_change_24h_pct": oi_24h,
        "source": BYBIT_SOURCE,
        "as_of": datetime.now(timezone.utc).isoformat(),
    }


def _aggregate(data, source):
    funding_rates = [item["funding_rate_pct"] for item in data.values()]
    funding_averages = [item["avg_funding_8_periods_pct"] for item in data.values()]
    oi_1h_changes = [item["oi_change_1h_pct"] for item in data.values()]
    oi_24h_changes = [item["oi_change_24h_pct"] for item in data.values()]
    data["summary"] = {
        "avg_funding_rate_pct": round(sum(funding_rates) / len(funding_rates), 4),
        "avg_funding_8_periods_pct": round(sum(funding_averages) / len(funding_averages), 4),
        "avg_oi_change_1h_pct": round(sum(oi_1h_changes) / len(oi_1h_changes), 2),
        "avg_oi_change_24h_pct": round(sum(oi_24h_changes) / len(oi_24h_changes), 2),
        "total_open_interest_notional": round(
            sum(item["open_interest_notional"] for item in data.values()), 2
        ),
        "source": source,
        "as_of": max(
            (item["as_of"] for item in data.values() if item.get("as_of")),
            default=None,
        ),
    }
    return data


def get_derivatives_data():
    try:
        return _aggregate(
            {symbol: _get_binance_symbol_data(symbol) for symbol in SYMBOLS},
            BINANCE_SOURCE,
        )
    except Exception as binance_error:
        try:
            return _aggregate(
                {symbol: _get_bybit_symbol_data(symbol) for symbol in SYMBOLS},
                BYBIT_SOURCE,
            )
        except Exception as bybit_error:
            return {
                "error": (
                    "Derivatives providers unavailable. "
                    f"Binance: {binance_error}; Bybit: {bybit_error}"
                )
            }
