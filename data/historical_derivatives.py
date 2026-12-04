"""Historical Binance USD-M futures funding and open-interest snapshots.

Funding history is paginated over the requested date range. Binance's
open-interest statistics endpoint only exposes a recent rolling window, so
coverage is returned explicitly and older dates are never filled with zeros.
"""
from datetime import datetime, timedelta, timezone

import requests


BASE_URL = "https://fapi.binance.com"
FUNDING_URL = f"{BASE_URL}/fapi/v1/fundingRate"
OPEN_INTEREST_URL = f"{BASE_URL}/futures/data/openInterestHist"
SYMBOLS = ("BTCUSDT", "ETHUSDT")
OPEN_INTEREST_MAX_DAYS = 30
OPEN_INTEREST_SAFE_LOOKBACK_DAYS = 29
FUNDING_PAGE_SIZE = 1000
OPEN_INTEREST_PAGE_SIZE = 500


def _get_json(url, params):
    response = requests.get(url, params=params, timeout=15)
    try:
        response.raise_for_status()
    except requests.HTTPError as error:
        detail = getattr(response, "text", "").strip()
        if detail:
            raise requests.HTTPError(
                f"{error} | Binance response: {detail[:500]}"
            ) from error
        raise
    payload = response.json()
    if not isinstance(payload, list):
        raise ValueError(f"Unexpected Binance response for {url}")
    return payload


def _fetch_paginated(url, params, timestamp_key, page_size):
    results = []
    cursor = params["startTime"]
    end_time = params["endTime"]
    while cursor <= end_time:
        page = _get_json(
            url,
            {**params, "startTime": cursor, "limit": page_size},
        )
        if not page:
            break
        page = sorted(page, key=lambda row: int(row[timestamp_key]))
        results.extend(page)
        last_timestamp = int(page[-1][timestamp_key])
        if len(page) < page_size or last_timestamp < cursor:
            break
        next_cursor = last_timestamp + 1
        if next_cursor <= cursor:
            break
        cursor = next_cursor
    deduplicated = {int(row[timestamp_key]): row for row in results}
    return [deduplicated[key] for key in sorted(deduplicated)]


def _open_interest_start_ms(requested_start_ms, now_ms):
    safe_window_ms = OPEN_INTEREST_SAFE_LOOKBACK_DAYS * 24 * 60 * 60 * 1000
    return max(int(requested_start_ms), int(now_ms) - safe_window_ms)


def fetch_historical_derivatives(start_ms, end_ms):
    """Fetch full-range funding and available recent hourly open interest."""
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    # Keep one day inside the rolling one-month boundary so request
    # latency cannot push startTime outside Binance's retained range.
    oi_start_ms = _open_interest_start_ms(start_ms, now_ms)
    oi_end_ms = min(int(end_ms), now_ms)

    output = {
        "source": "Binance USD-M Futures API",
        "funding": {},
        "open_interest": {},
        "coverage": {
            "requested_start_ms": int(start_ms),
            "requested_end_ms": int(end_ms),
            "funding_start_ms": int(start_ms),
            "funding_end_ms": int(end_ms),
            "open_interest_start_ms": oi_start_ms if oi_start_ms <= oi_end_ms else None,
            "open_interest_end_ms": oi_end_ms if oi_start_ms <= oi_end_ms else None,
            "open_interest_max_lookback_days": OPEN_INTEREST_MAX_DAYS,
            "open_interest_query_lookback_days": OPEN_INTEREST_SAFE_LOOKBACK_DAYS,
            "errors": {},
        },
    }

    for symbol in SYMBOLS:
        try:
            output["funding"][symbol] = _fetch_paginated(
                FUNDING_URL,
                {"symbol": symbol, "startTime": int(start_ms), "endTime": int(end_ms)},
                "fundingTime",
                FUNDING_PAGE_SIZE,
            )
        except (requests.RequestException, ValueError, KeyError, TypeError) as error:
            output["funding"][symbol] = []
            output["coverage"]["errors"][f"funding_{symbol}"] = str(error)

        if oi_start_ms > oi_end_ms:
            output["open_interest"][symbol] = []
            continue

        try:
            output["open_interest"][symbol] = _fetch_paginated(
                OPEN_INTEREST_URL,
                {
                    "symbol": symbol,
                    "period": "1h",
                    "startTime": oi_start_ms,
                    "endTime": oi_end_ms,
                },
                "timestamp",
                OPEN_INTEREST_PAGE_SIZE,
            )
        except (requests.RequestException, ValueError, KeyError, TypeError) as error:
            output["open_interest"][symbol] = []
            output["coverage"]["errors"][f"open_interest_{symbol}"] = str(error)

    output["coverage"]["funding_records"] = {
        symbol: len(output["funding"].get(symbol, [])) for symbol in SYMBOLS
    }
    output["coverage"]["open_interest_records"] = {
        symbol: len(output["open_interest"].get(symbol, [])) for symbol in SYMBOLS
    }
    return output


def _date_end_ms(signal_date):
    end_of_day = datetime.combine(
        signal_date,
        datetime.max.time(),
        tzinfo=timezone.utc,
    )
    return int(end_of_day.timestamp() * 1000)


def _percent_change(current, prior):
    if prior <= 0:
        return None
    return (current / prior - 1) * 100


def _oi_changes_as_of(rows, as_of_ms):
    eligible = sorted(
        (row for row in rows if int(row["timestamp"]) <= as_of_ms),
        key=lambda row: int(row["timestamp"]),
    )
    if not eligible:
        return None
    latest = eligible[-1]
    latest_time = int(latest["timestamp"])
    if as_of_ms - latest_time > 2 * 60 * 60 * 1000:
        return None
    latest_value = float(latest["sumOpenInterest"])
    one_hour_target = latest_time - 60 * 60 * 1000
    day_target = latest_time - 24 * 60 * 60 * 1000
    prior_hour = next(
        (row for row in reversed(eligible[:-1]) if int(row["timestamp"]) <= one_hour_target),
        None,
    )
    prior_day = next(
        (row for row in reversed(eligible[:-1]) if int(row["timestamp"]) <= day_target),
        None,
    )
    if prior_hour is None or prior_day is None:
        return None
    if one_hour_target - int(prior_hour["timestamp"]) > 2 * 60 * 60 * 1000:
        return None
    if day_target - int(prior_day["timestamp"]) > 3 * 60 * 60 * 1000:
        return None
    one_hour_change = _percent_change(
        latest_value,
        float(prior_hour["sumOpenInterest"]),
    )
    day_change = _percent_change(
        latest_value,
        float(prior_day["sumOpenInterest"]),
    )
    if one_hour_change is None or day_change is None:
        return None
    return {
        "oi_change_1h_pct": round(one_hour_change, 2),
        "oi_change_24h_pct": round(day_change, 2),
    }


def build_historical_derivatives_snapshot(history, signal_date):
    """Build the live DerivativesAgent input using only data known by that date."""
    as_of_ms = _date_end_ms(signal_date)
    snapshot = {}
    funding_values = []
    funding_averages = []
    oi_1h_values = []
    oi_24h_values = []

    for symbol in SYMBOLS:
        funding_rows = sorted(
            (
                row for row in history.get("funding", {}).get(symbol, [])
                if int(row["fundingTime"]) <= as_of_ms
            ),
            key=lambda row: int(row["fundingTime"]),
        )
        if len(funding_rows) < 8:
            return None
        recent_funding = [float(row["fundingRate"]) * 100 for row in funding_rows[-8:]]
        current_funding = recent_funding[-1]
        if current_funding > recent_funding[0]:
            trend = "rising"
        elif current_funding < recent_funding[0]:
            trend = "falling"
        else:
            trend = "neutral"

        oi_change = _oi_changes_as_of(
            history.get("open_interest", {}).get(symbol, []),
            as_of_ms,
        )
        if oi_change is None:
            return None

        funding_values.append(current_funding)
        funding_averages.append(sum(recent_funding) / len(recent_funding))
        oi_1h_values.append(oi_change["oi_change_1h_pct"])
        oi_24h_values.append(oi_change["oi_change_24h_pct"])
        snapshot[symbol] = {
            "funding_rate_pct": round(current_funding, 4),
            "avg_funding_8_periods_pct": round(
                sum(recent_funding) / len(recent_funding),
                4,
            ),
            "funding_trend": trend,
            **oi_change,
            "source": history.get("source", "Binance USD-M Futures API"),
            "as_of": datetime.fromtimestamp(
                int(funding_rows[-1]["fundingTime"]) / 1000,
                tz=timezone.utc,
            ).isoformat(),
        }

    snapshot["summary"] = {
        "avg_funding_rate_pct": round(sum(funding_values) / len(funding_values), 4),
        "avg_funding_8_periods_pct": round(
            sum(funding_averages) / len(funding_averages),
            4,
        ),
        "avg_oi_change_1h_pct": round(sum(oi_1h_values) / len(oi_1h_values), 2),
        "avg_oi_change_24h_pct": round(sum(oi_24h_values) / len(oi_24h_values), 2),
        "source": history.get("source", "Binance USD-M Futures API"),
        "as_of": signal_date.isoformat(),
    }
    return snapshot
