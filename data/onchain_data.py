from datetime import datetime, timezone, timedelta
from concurrent.futures import ThreadPoolExecutor
import math

import requests


BASE_URL = "https://api.blockchain.info/charts"
SOURCE_NAME = "Blockchain.com Charts API"


def _get_chart(chart_name, timespan="7days"):
    metric = {"hash-rate": "HashRate", "market-price": "PriceUSD", "n-transactions": "TxCnt"}[chart_name]
    if timespan == "7days":
        try:
            response = requests.get(
                "https://community-api.coinmetrics.io/v4/timeseries/asset-metrics",
                params={"assets": "btc", "metrics": metric, "frequency": "1d",
                        "start_time": (datetime.now(timezone.utc) - timedelta(days=9)).date().isoformat(),
                        "page_size": 20},
                timeout=(3, 5),
            )
            response.raise_for_status()
            values = []
            for row in response.json()["data"]:
                if row.get(metric) is None:
                    continue
                value = float(row[metric])
                if math.isfinite(value):
                    values.append({"x": datetime.fromisoformat(row["time"].replace("Z", "+00:00")).timestamp(),
                                   "y": value, "source": "Coin Metrics Community API"})
            values.sort(key=lambda row: row["x"])
            if len(values) >= 8:
                return values[-8:]
        except (requests.RequestException, ValueError, KeyError, TypeError):
            pass
    response = requests.get(
        f"{BASE_URL}/{chart_name}",
        params={"timespan": timespan, "format": "json"},
        timeout=(3, 5),
    )
    response.raise_for_status()
    values = response.json().get("values", [])
    if len(values) < 2:
        raise ValueError("Insufficient chart data")
    return values


def _calculate_change(values):
    if len(values) < 2:
        return None

    latest = float(values[-1]["y"])
    previous = float(values[-2]["y"])

    if previous == 0:
        return None

    return ((latest - previous) / previous) * 100


def _calculate_period_change(values):
    if len(values) < 2:
        return None

    latest = float(values[-1]["y"])
    first = float(values[0]["y"])

    if first == 0:
        return None

    return ((latest - first) / first) * 100


def _source_metadata(values):
    metadata = {"source": values[-1].get("source", SOURCE_NAME) if values else SOURCE_NAME}

    if values:
        try:
            timestamp = float(values[-1]["x"])
            if timestamp > 10_000_000_000:
                timestamp /= 1000
            metadata["as_of"] = datetime.fromtimestamp(
                timestamp,
                tz=timezone.utc,
            ).isoformat()
        except (KeyError, TypeError, ValueError, OSError):
            pass

    return metadata


def get_onchain_data():
    try:
        data = {}
        metadata = {}

        errors = {}
        def fetch_chart(name):
            try:
                return _get_chart(name, "7days")
            except (requests.RequestException, ValueError) as error:
                errors[name] = str(error)
                return []

        # --------------------------------------------------
        # HASHRATE
        # --------------------------------------------------

        with ThreadPoolExecutor(max_workers=3) as pool:
            hash_rate, market_price, transactions = pool.map(fetch_chart, ("hash-rate", "market-price", "n-transactions"))

        hashrate_1d = _calculate_change(
            hash_rate
        )

        hashrate_7d = _calculate_period_change(
            hash_rate
        )

        if hashrate_1d is not None:
            data["hashrate_change_pct"] = round(
                hashrate_1d,
                2,
            )
            metadata["hashrate_change_pct"] = _source_metadata(hash_rate)

        if hashrate_7d is not None:
            data["hashrate_7d_change_pct"] = round(
                hashrate_7d,
                2,
            )
            metadata["hashrate_7d_change_pct"] = _source_metadata(hash_rate)

        # --------------------------------------------------
        # BTC PRICE
        # --------------------------------------------------



        price_1d = _calculate_change(
            market_price
        )

        price_7d = _calculate_period_change(
            market_price
        )

        if price_1d is not None:
            data["btc_price_change_pct"] = round(
                price_1d,
                2,
            )
            metadata["btc_price_change_pct"] = _source_metadata(market_price)

        if price_7d is not None:
            data["btc_price_7d_change_pct"] = round(
                price_7d,
                2,
            )
            metadata["btc_price_7d_change_pct"] = _source_metadata(market_price)

        # --------------------------------------------------
        # TRANSACTION ACTIVITY
        # --------------------------------------------------



        tx_change = _calculate_change(
            transactions
        )

        tx_7d_change = _calculate_period_change(
            transactions
        )

        if tx_change is not None:
            data["transactions_change_pct"] = round(
                tx_change,
                2,
            )
            metadata["transactions_change_pct"] = _source_metadata(transactions)

        if tx_7d_change is not None:
            data["transactions_7d_change_pct"] = round(
                tx_7d_change,
                2,
            )
            metadata["transactions_7d_change_pct"] = _source_metadata(transactions)

        # --------------------------------------------------
        # VALIDATION
        # --------------------------------------------------

        if not data:
            return {
                "error": "No usable on-chain data returned.", "source_errors": errors
            }

        if errors:
            data["source_errors"] = errors
        data["_metadata"] = metadata
        return data

    except requests.RequestException as error:
        return {
            "error": f"On-chain API request failed: {error}"
        }

    except (KeyError, TypeError, ValueError, IndexError) as error:
        return {
            "error": f"On-chain data parsing failed: {error}"
        }


def get_historical_onchain_data():
    charts = {}
    try:
        for chart in ("hash-rate", "market-price", "n-transactions"):
            charts[chart] = _get_chart(chart, "all")
        return {"source": SOURCE_NAME, "charts": charts}
    except requests.RequestException as error:
        return {"source": SOURCE_NAME, "charts": {}, "error": str(error)}
