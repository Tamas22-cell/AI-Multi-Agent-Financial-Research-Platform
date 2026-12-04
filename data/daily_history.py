"""Source selection and freshness checks for daily equity and crypto bars."""

from datetime import date, datetime, timezone

from data.twelvedata_provider import TwelveDataError, get_daily_history


REQUEST_TIMEOUT_SECONDS = 10


def daily_freshness(as_of, *, crypto):
    try:
        bar_date = date.fromisoformat(as_of[:10])
    except (TypeError, ValueError):
        return "unknown"

    age = (datetime.now(timezone.utc).date() - bar_date).days
    if age < 0:
        return "unknown"
    # Allow weekends and common holiday weekends for US equities.
    return "stale" if age > (1 if crypto else 4) else "recent"


def select_daily_history(primary_symbol, yahoo_history, *, crypto):
    primary = None
    if primary_symbol:
        try:
            result = get_daily_history(primary_symbol, outputsize=8)
        except TwelveDataError:
            result = None

        if result and len(result["bars"]) >= 8:
            bars = result["bars"]
            as_of = bars[-1]["datetime"]
            freshness = daily_freshness(as_of, crypto=crypto)
            primary = (bars, result["source"], as_of, freshness)
            if freshness == "recent":
                return primary

    try:
        fallback = yahoo_history()
    except Exception:
        if primary is not None:
            return primary
        raise

    if fallback is None:
        return primary

    bars, as_of = fallback
    freshness = daily_freshness(as_of, crypto=crypto)
    if primary is not None and freshness != "recent":
        if (freshness == "unknown" or
                (primary[3] == "stale" and primary[2][:10] > as_of[:10])):
            return primary
    source = "Yahoo Finance fallback" if primary_symbol else "Yahoo Finance"
    return bars, source, as_of, freshness
