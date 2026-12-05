"""Historical walk-forward replay for agents with reproducible price-based inputs.

This is exploratory research only. It does not create live signal-history records
or fabricate missing historical market, derivatives, on-chain, or headline data.
"""

import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import yfinance as yf

from agents.crypto_agent import CryptoAgent
from agents.derivatives_agent import DerivativesAgent
from agents.macro_agent import MacroAgent
from agents.news_agent import NewsAgent
from agents.geopolitical_agent import GeopoliticalAgent
from agents.onchain_agent import OnChainAgent
from agents.risk_agent import RiskAgent
from agents.stock_agent import StockAgent
from agents.technical_agent import TechnicalAgent
from data.technical_data import get_technical_data
from data.onchain_data import get_historical_onchain_data
from data.historical_headlines import fetch_historical_headlines, headlines_as_of
from data.historical_derivatives import build_historical_derivatives_snapshot, fetch_historical_derivatives
from evaluation import SignalEvaluator


OUTPUT_FILE = Path("reports/output/historical_backtest.json")
SOURCE_NAME = "Yahoo Finance historical replay"
PRICE_SYMBOLS = {
    "DX-Y.NYB",
    "^TNX",
    "^GSPC",
    "^IXIC",
    "SPY",
    "QQQ",
    "DIA",
    "IWM",
    "GOOGL",
    "NVDA",
    "AAPL",
    "MSFT",
    "BTC-USD",
    "ETH-USD",
    "SOL-USD",
}
AGENT_BENCHMARKS = {
    "macro": "SPY",
    "stock": "SPY",
    "crypto": "BTC-USD",
    "technical": "SPY",
}


def _safe_json(value):
    if isinstance(value, float):
        return value if pd.notna(value) else None
    if isinstance(value, dict):
        return {key: _safe_json(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_safe_json(item) for item in value]
    return value


def _index_date(value):
    timestamp = pd.Timestamp(value)
    if timestamp.tzinfo is not None:
        timestamp = timestamp.tz_localize(None)
    return timestamp.date()


def _history_as_of(history, target_date):
    if history is None or history.empty:
        return history
    mask = [_index_date(value) <= target_date for value in history.index]
    return history.loc[mask]


def _close_series(history):
    if history is None or history.empty or "Close" not in history:
        return pd.Series(dtype=float)
    return history["Close"].dropna()


def _price_on_or_before(series, target_date):
    if series is None or series.empty:
        return None
    eligible = [
        position
        for position, index_value in enumerate(series.index)
        if _index_date(index_value) <= target_date
    ]
    return float(series.iloc[eligible[-1]]) if eligible else None


def _price_on_or_after(series, target_date):
    if series is None or series.empty:
        return None
    for index_value, value in series.items():
        if _index_date(index_value) >= target_date:
            return float(value), _index_date(index_value)
    return None


def _change(latest, previous):
    if previous is None or previous == 0:
        return 0.0
    return ((latest - previous) / previous) * 100


def _market_data(history, name):
    close = _close_series(history)
    if len(close) < 8:
        return None

    latest = float(close.iloc[-1])
    as_of = _index_date(close.index[-1]).isoformat()
    return {
        "price": latest,
        "change_pct": _change(latest, float(close.iloc[-2])),
        "change_7d_pct": _change(latest, float(close.iloc[-8])),
        "source": SOURCE_NAME,
        "as_of": as_of,
    }


def _build_macro_data(histories, signal_date):
    symbols = {
        "DXY": "DX-Y.NYB",
        "US10Y": "^TNX",
        "SP500": "^GSPC",
        "NASDAQ": "^IXIC",
    }
    output = {}
    for name, ticker in symbols.items():
        point = _market_data(_history_as_of(histories.get(ticker), signal_date), name)
        if point:
            point["price"] = round(point["price"], 4)
            point["change_pct"] = round(point["change_pct"], 2)
            point["change_7d_pct"] = round(point["change_7d_pct"], 2)
            output[name] = point
    return output


def _build_stock_data(histories, signal_date):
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
    output = {}
    for name, ticker in symbols.items():
        point = _market_data(_history_as_of(histories.get(ticker), signal_date), name)
        if point:
            output[name] = {
                **point,
                "price": round(point["price"], 2),
                "change_pct": round(point["change_pct"], 2),
                "change_7d_pct": round(point["change_7d_pct"], 2),
            }
    return output


def _build_crypto_data(histories, signal_date):
    symbols = {
        "BTC": "BTC-USD",
        "ETH": "ETH-USD",
        "SOL": "SOL-USD",
    }
    output = {}
    for name, ticker in symbols.items():
        history = _history_as_of(histories.get(ticker), signal_date)
        close = _close_series(history)
        if len(close) < 2:
            continue

        latest = float(close.iloc[-1])
        close_7d = float(close.iloc[-8]) if len(close) >= 8 else latest
        volumes = (
            history["Volume"].fillna(0).astype(float)
            if history is not None and "Volume" in history
            else pd.Series([0.0] * len(close), index=close.index)
        )
        volume_window = volumes.iloc[-7:]
        average_volume = float(volume_window.mean()) if len(volume_window) else 0.0
        latest_volume = float(volumes.iloc[-1]) if len(volumes) else 0.0

        output[name] = {
            "price": round(latest, 2),
            "change_pct": round(_change(latest, float(close.iloc[-2])), 2),
            "change_7d_pct": round(_change(latest, close_7d), 2),
            "latest_volume": round(latest_volume, 2),
            "avg_volume_7d": round(average_volume, 2),
            "volume_ratio": round(latest_volume / average_volume, 2) if average_volume > 0 else 1.0,
            "source": SOURCE_NAME,
            "as_of": _index_date(close.index[-1]).isoformat(),
        }

    if "BTC" in output and "ETH" in output:
        output["RELATIVE_STRENGTH"] = {
            "btc_vs_eth_7d": round(
                output["BTC"]["change_7d_pct"] - output["ETH"]["change_7d_pct"],
                2,
            )
        }
    return output


def _download_histories(period):
    histories = {}
    for symbol in sorted(PRICE_SYMBOLS):
        try:
            frame = yf.Ticker(symbol).history(
                period=period,
                interval="1d",
                auto_adjust=True,
            )
            if frame is not None and not frame.empty and "Close" in frame:
                histories[symbol] = frame.dropna(subset=["Close"]).copy()
        except Exception:
            continue
    return histories


def _new_bucket():
    return {
        "evaluated": 0,
        "correct": 0,
        "incorrect": 0,
        "directional_evaluated": 0,
        "directional_scored": 0,
        "directional_correct": 0,
        "thresholded_directional_correct": 0,
        "avg_score_sum": 0.0,
        "avg_confidence_sum": 0.0,
        "benchmark_return_sum": 0.0,
        "gross_directional_return_sum": 0.0,
        "bullish_signals": 0,
        "neutral_signals": 0,
        "bearish_signals": 0,
    }


def _finish_bucket(bucket):
    evaluated = bucket["evaluated"]
    return {
        "evaluated": evaluated,
        "correct": bucket["correct"],
        "incorrect": bucket["incorrect"],
        "accuracy_pct": round(bucket["correct"] / evaluated * 100, 2) if evaluated else None,
        "directional_signal_count": bucket["directional_evaluated"],
        "directional_coverage_pct": round(bucket["directional_evaluated"] / evaluated * 100, 2) if evaluated else None,
        "directional_scored_count": bucket["directional_scored"],
        "directional_accuracy_pct": round(bucket["directional_correct"] / bucket["directional_scored"] * 100, 2) if bucket["directional_scored"] else None,
        "thresholded_directional_accuracy_pct": round(bucket["thresholded_directional_correct"] / bucket["directional_evaluated"] * 100, 2) if bucket["directional_evaluated"] else None,
        "average_score": round(bucket["avg_score_sum"] / evaluated, 4) if evaluated else None,
        "average_confidence": round(bucket["avg_confidence_sum"] / evaluated, 4) if evaluated else None,
        "average_benchmark_return_pct": round(bucket["benchmark_return_sum"] / evaluated, 4) if evaluated else None,
        "average_gross_directional_return_pct": round(bucket["gross_directional_return_sum"] / evaluated, 4) if evaluated else None,
        "signals": {
            "bullish": bucket["bullish_signals"],
            "neutral": bucket["neutral_signals"],
            "bearish": bucket["bearish_signals"],
        },
    }



def _non_overlapping_summary(
    samples,
    agent_name,
    horizon,
    benchmark_close,
    cost_bps_per_side=0.0,
):
    """Compound directional trades without overlapping holding periods."""
    candidates = sorted(
        (
            sample
            for sample in samples
            if sample["agent"] == agent_name
            and horizon in sample["horizons"]
            and sample["signal"] in {"bullish", "bearish"}
        ),
        key=lambda sample: sample["signal_date"],
    )
    equity = 1.0
    benchmark_equity = 1.0
    peak = 1.0
    max_drawdown_pct = 0.0
    last_exit = None
    trade_count = 0
    gross_winners = 0
    net_winners = 0
    cost_factor = 1 - cost_bps_per_side / 10000

    for sample in candidates:
        entry_date = datetime.fromisoformat(sample["signal_date"]).date()
        horizon_result = sample["horizons"][horizon]
        exit_date = datetime.fromisoformat(horizon_result["future_date"]).date()
        if last_exit is not None and entry_date <= last_exit:
            continue

        entry_price = _price_on_or_before(benchmark_close, entry_date)
        exit_price = _price_on_or_before(benchmark_close, exit_date)
        if entry_price is None or exit_price is None or entry_price <= 0:
            continue

        direction = 1.0 if sample["signal"] == "bullish" else -1.0
        market_return = (exit_price / entry_price - 1) * 100
        gross_trade_return = direction * market_return
        net_trade_factor = (1 + gross_trade_return / 100) * cost_factor * cost_factor
        net_trade_return = (net_trade_factor - 1) * 100

        benchmark_equity *= 1 + market_return / 100
        equity *= cost_factor
        if peak > 0:
            max_drawdown_pct = min(max_drawdown_pct, (equity / peak - 1) * 100)

        for index_value, price in benchmark_close.items():
            current_date = _index_date(index_value)
            if current_date <= entry_date or current_date > exit_date:
                continue
            marked_equity = equity * (
                1 + direction * (float(price) / entry_price - 1)
            )
            if marked_equity > peak:
                peak = marked_equity
            if peak > 0:
                max_drawdown_pct = min(
                    max_drawdown_pct,
                    (marked_equity / peak - 1) * 100,
                )

        equity *= (1 + gross_trade_return / 100) * cost_factor
        if equity > peak:
            peak = equity
        if peak > 0:
            max_drawdown_pct = min(
                max_drawdown_pct,
                (equity / peak - 1) * 100,
            )

        trade_count += 1
        gross_winners += int(gross_trade_return > 0)
        net_winners += int(net_trade_return > 0)
        last_exit = exit_date

    gross_equity = equity / (cost_factor ** (2 * trade_count)) if trade_count and cost_factor else equity
    return {
        "trades": trade_count,
        "gross_win_rate_pct": round(gross_winners / trade_count * 100, 2) if trade_count else None,
        "net_win_rate_pct": round(net_winners / trade_count * 100, 2) if trade_count else None,
        "compounded_gross_return_pct": round((gross_equity - 1) * 100, 4),
        "compounded_net_return_pct": round((equity - 1) * 100, 4),
        "benchmark_compounded_gross_return_pct": round((benchmark_equity - 1) * 100, 4),
        "net_excess_vs_benchmark_pct_points": round(
            ((equity - 1) - (benchmark_equity - 1)) * 100,
            4,
        ),
        "cost_bps_per_side": cost_bps_per_side,
        "max_drawdown_pct": round(max_drawdown_pct, 4),
        "overlap_policy": "One directional position at a time; signals during an open holding period are skipped.",
        "drawdown_method": "Daily close-to-close mark-to-market during open positions.",
    }


def _build_risk_input(histories, signal_date, lookback_days=90):
    start_date = signal_date - timedelta(days=lookback_days)
    closes = {}
    for symbol in ("SPY", "QQQ", "BTC-USD", "ETH-USD"):
        series = _close_series(histories.get(symbol))
        selected = series.loc[[start_date <= _index_date(v) <= signal_date for v in series.index]]
        if len(selected) >= 20:
            closes[symbol] = selected.astype(float)
    if not closes:
        return None
    prices = pd.concat(closes, axis=1).dropna(how="all")
    returns = prices.pct_change().dropna(how="all")
    if returns.empty:
        return None
    volatility = returns.std() * (252 ** 0.5)
    correlations = []
    for left in range(len(prices.columns)):
        for right in range(left + 1, len(prices.columns)):
            value = returns.iloc[:, [left, right]].corr().iloc[0, 1]
            if pd.notna(value):
                correlations.append(float(value))
    normalized = prices / prices.iloc[0]
    drawdowns = ((normalized / normalized.cummax()) - 1).min()
    return {"avg_volatility": round(float(volatility.mean()), 4), "avg_correlation": round(sum(correlations) / len(correlations), 4) if correlations else 0.0, "max_drawdown": round(float(drawdowns.min()), 4), "volatility": {k: round(float(v), 4) for k, v in volatility.items()}, "max_drawdowns": {k: round(float(v), 4) for k, v in drawdowns.items()}, "_metadata": {"source": SOURCE_NAME, "as_of": signal_date.isoformat()}}


def _future_risk_target(histories, signal_date, horizon_days):
    end_date = signal_date + timedelta(days=horizon_days)
    if horizon_days <= 1:
        daily_returns = []
        for symbol in ("SPY", "QQQ", "BTC-USD", "ETH-USD"):
            series = _close_series(histories.get(symbol))
            start_price = _price_on_or_before(series, signal_date)
            next_price = _price_on_or_after(series, signal_date + timedelta(days=1))
            if start_price and next_price and next_price[0] > 0:
                daily_returns.append(next_price[0] / start_price - 1)
        if not daily_returns:
            return None
        avg_abs_return = sum(abs(value) for value in daily_returns) / len(daily_returns)
        worst_return = min(daily_returns)
        return {
            "future_avg_volatility": None,
            "future_worst_drawdown": round(worst_return, 4),
            "future_avg_absolute_return": round(avg_abs_return, 4),
            "high_risk": avg_abs_return >= 0.02 or worst_return <= -0.05,
            "target_end_date": end_date.isoformat(),
            "target_rule": "High risk if mean absolute next-trading-day cross-asset return >= 2% or any asset return <= -5%.",
        }
    future = {}
    for symbol in ("SPY", "QQQ", "BTC-USD", "ETH-USD"):
        series = _close_series(histories.get(symbol))
        selected = series.loc[[signal_date < _index_date(v) <= end_date for v in series.index]].astype(float)
        if len(selected) >= 3:
            future[symbol] = selected
    if not future:
        return None
    prices = pd.concat(future, axis=1, sort=True).dropna(how="all")
    returns = prices.pct_change().dropna(how="all")
    if returns.empty:
        return None
    avg_vol = float((returns.std() * (252 ** 0.5)).mean())
    normalized = prices / prices.iloc[0]
    worst_dd = float(((normalized / normalized.cummax()) - 1).min().min())
    return {
        "future_avg_volatility": round(avg_vol, 4),
        "future_worst_drawdown": round(worst_dd, 4),
        "high_risk": avg_vol >= 0.40 or abs(worst_dd) >= 0.15,
        "target_end_date": end_date.isoformat(),
        "target_rule": "High risk if forward annualized cross-asset volatility >= 40% or forward worst drawdown <= -15%.",
    }


def _geopolitical_prediction(signal):
    """Treat escalation as high risk; neutral/de-escalation as low risk."""
    return "high" if signal == "bearish" else "low"


def _geopolitical_signal_diagnostic(signal_date, signal, score, confidence, evidence, headline_data):
    """Keep enough per-date evidence to explain a geopolitical signal."""
    evidence_fields = (
        "processed_headlines",
        "escalation_headlines",
        "deescalation_headlines",
        "mixed_headlines",
        "escalation_score",
        "deescalation_score",
        "energy_risk_score",
        "geopolitical_balance",
        "severe_event_count",
        "energy_event_count",
        "matched_headline_samples",
    )
    titles = []
    seen = set()
    for item in headline_data:
        title = item.get("title", "") if isinstance(item, dict) else str(item)
        title = str(title).strip()
        normalized = title.casefold()
        if title and normalized not in seen:
            titles.append(title)
            seen.add(normalized)

    return {
        "signal_date": signal_date.isoformat(),
        "signal": signal,
        "score": score,
        "confidence": confidence,
        "headline_count": len(headline_data),
        "headline_titles_sample": titles[:30],
        "evidence": {key: evidence.get(key) for key in evidence_fields},
    }


def _risk_horizon_summary(records):
    rows = [item for item in records if item["target"] is not None]
    if not rows:
        return {
            "evaluated": 0,
            "accuracy_pct": None,
            "majority_class_baseline_accuracy_pct": None,
            "balanced_accuracy_pct": None,
            "high_risk_count": 0,
            "predicted_high_risk_count": 0,
        }

    predicted = [item["prediction"] == "high" for item in rows]
    actual = [item["target"]["high_risk"] for item in rows]
    tp = sum(p and a for p, a in zip(predicted, actual))
    fp = sum(p and not a for p, a in zip(predicted, actual))
    fn = sum(not p and a for p, a in zip(predicted, actual))
    tn = len(rows) - tp - fp - fn

    high_risk_count = sum(actual)
    low_risk_count = len(actual) - high_risk_count
    sensitivity = tp / high_risk_count if high_risk_count else None
    specificity = tn / low_risk_count if low_risk_count else None
    balanced_accuracy = (
        round((sensitivity + specificity) / 2 * 100, 2)
        if sensitivity is not None and specificity is not None
        else None
    )
    baseline_accuracy = max(high_risk_count, low_risk_count) / len(rows) * 100

    return {
        "evaluated": len(rows),
        "accuracy_pct": round((tp + tn) / len(rows) * 100, 2),
        "majority_class_baseline_accuracy_pct": round(baseline_accuracy, 2),
        "balanced_accuracy_pct": balanced_accuracy,
        "high_risk_count": high_risk_count,
        "high_risk_rate_pct": round(high_risk_count / len(rows) * 100, 2),
        "predicted_high_risk_count": sum(predicted),
        "precision_pct": round(tp / (tp + fp) * 100, 2) if tp + fp else None,
        "recall_pct": round(sensitivity * 100, 2) if sensitivity is not None else None,
        "specificity_pct": round(specificity * 100, 2) if specificity is not None else None,
        "confusion_matrix": {
            "true_positive": tp,
            "false_positive": fp,
            "true_negative": tn,
            "false_negative": fn,
        },
        "label": rows[0]["target"].get(
            "target_rule",
            "Forward cross-asset realized risk threshold.",
        ),
    }


def _historical_onchain_snapshot(history, signal_date):
    if not history or history.get("error"):
        return None
    cutoff = datetime.combine(
        signal_date + timedelta(days=1),
        datetime.min.time(),
        timezone.utc,
    ).timestamp()
    chart_fields = {
        "hash-rate": ("hashrate_change_pct", "hashrate_7d_change_pct"),
        "market-price": ("btc_price_change_pct", "btc_price_7d_change_pct"),
        "n-transactions": ("transactions_change_pct", "transactions_7d_change_pct"),
    }
    output = {}
    for chart, fields in chart_fields.items():
        rows = sorted(
            (row for row in history.get("charts", {}).get(chart, []) if float(row.get("x", 0)) < cutoff),
            key=lambda row: float(row["x"]),
        )
        if not rows:
            return None
        latest = rows[-1]
        for days, field in ((1, fields[0]), (7, fields[1])):
            target = float(latest["x"]) - days * 86400
            prior = next(
                (row for row in reversed(rows[:-1]) if float(row["x"]) <= target),
                None,
            )
            if prior is None or float(prior["y"]) == 0:
                return None
            output[field] = round((float(latest["y"]) / float(prior["y"]) - 1) * 100, 2)
    return output


def run_backtest(period="2y", cost_bps_per_side=0.0):
    if cost_bps_per_side < 0:
        raise ValueError("Cost per side must be non-negative.")
    histories = _download_histories(period)
    spy_close = _close_series(histories.get("SPY"))
    if len(spy_close) < 100:
        raise RuntimeError("Not enough SPY history was downloaded to warm up the agents.")

    risk_agent = RiskAgent()
    onchain_agent = OnChainAgent()
    onchain_history = get_historical_onchain_data()
    agent_instances = {
        "macro": MacroAgent(),
        "stock": StockAgent(),
        "crypto": CryptoAgent(),
        "technical": TechnicalAgent(),
    }
    evaluator = SignalEvaluator()
    horizon_days = evaluator.horizons
    risk_records = {horizon: [] for horizon in horizon_days}
    onchain_buckets = {horizon: _new_bucket() for horizon in horizon_days}
    onchain_samples = []
    onchain_signal_dates = set()
    history_dates = [_index_date(value) for value in spy_close.index]
    first_signal_index = 65
    last_signal_date = history_dates[-1] - timedelta(days=max(horizon_days.values()))
    signal_dates = [
        date
        for date in history_dates[first_signal_index:]
        if date <= last_signal_date
    ]

    if not signal_dates:
        raise RuntimeError("The downloaded history has no dates with complete forward horizons.")

    headline_start = history_dates[first_signal_index]
    headline_end = history_dates[-1]
    print(
        f"Fetching date-filtered headline archive: {headline_start} to {headline_end}",
        flush=True,
    )

    def _headline_progress(completed, total, day):
        print(
            f"Historical headlines: {completed}/{total} days processed "
            f"(completed: {day})",
            flush=True,
        )

    historical_headlines = fetch_historical_headlines(
        headline_start,
        headline_end,
        progress_callback=_headline_progress,
    )
    news_agent = NewsAgent()
    geopolitical_agent = GeopoliticalAgent()
    headline_agents = {"news": news_agent, "geopolitical": geopolitical_agent}
    headline_buckets = {name: {h: _new_bucket() for h in horizon_days} for name in headline_agents}
    headline_samples = {name: [] for name in headline_agents}
    headline_signal_dates = {name: set() for name in headline_agents}
    headline_geopolitical_risk_records = {horizon: [] for horizon in horizon_days}
    geopolitical_signal_counts = {"bullish": 0, "neutral": 0, "bearish": 0}
    geopolitical_signal_diagnostics = []

    derivative_start_ms = int(
        datetime.combine(
            history_dates[first_signal_index],
            datetime.min.time(),
            tzinfo=timezone.utc,
        ).timestamp() * 1000
    )
    derivative_end_ms = int(
        datetime.combine(
            history_dates[-1] + timedelta(days=1),
            datetime.min.time(),
            tzinfo=timezone.utc,
        ).timestamp() * 1000
    ) - 1
    derivative_history = fetch_historical_derivatives(
        derivative_start_ms,
        derivative_end_ms,
    )
    derivative_agent = DerivativesAgent()
    derivative_buckets = {
        horizon: _new_bucket() for horizon in horizon_days
    }
    derivative_samples = []
    derivative_signal_dates = set()

    buckets = {
        agent: {horizon: _new_bucket() for horizon in horizon_days}
        for agent in agent_instances
    }
    samples = []

    for signal_date in signal_dates:
        views = {
            symbol: _history_as_of(history, signal_date)
            for symbol, history in histories.items()
        }
        inputs = {
            "macro": _build_macro_data(views, signal_date),
            "stock": _build_stock_data(views, signal_date),
            "crypto": _build_crypto_data(views, signal_date),
            "technical": get_technical_data(
                ticker="BTC-USD",
                history=views.get("BTC-USD", pd.DataFrame()).tail(130),
            ),
        }

        risk_input = _build_risk_input(histories, signal_date)
        if risk_input:
            risk_result = risk_agent.analyze(risk_input)
            risk_signal = str(risk_result.get("signal", "neutral")).lower()
            for horizon, days_forward in horizon_days.items():
                target = _future_risk_target(histories, signal_date, days_forward)
                if target is not None:
                    risk_records[horizon].append({"signal_date": signal_date.isoformat(), "horizon": horizon, "signal": risk_signal, "score": float(risk_result.get("score", 0.5)), "prediction": "high" if risk_signal == "bearish" else "low", "target": target})

        for agent_name, agent in agent_instances.items():
            agent_result = agent.analyze(inputs[agent_name])
            signal = str(agent_result.get("signal", "neutral")).lower()
            if signal not in {"bullish", "neutral", "bearish"}:
                continue

            benchmark = AGENT_BENCHMARKS[agent_name]
            benchmark_close = _close_series(histories.get(benchmark))
            start_price = _price_on_or_before(benchmark_close, signal_date)
            if start_price is None or start_price <= 0:
                continue

            sample = {
                "signal_date": signal_date.isoformat(),
                "agent": agent_name,
                "benchmark": benchmark,
                "signal": signal,
                "score": float(agent_result.get("score", 0.5)),
                "confidence": float(agent_result.get("confidence", 0.0)),
                "horizons": {},
            }

            for horizon, days_forward in horizon_days.items():
                target_date = signal_date + timedelta(days=days_forward)
                future = _price_on_or_after(benchmark_close, target_date)
                if future is None:
                    continue

                future_price, future_date = future
                market_return = ((future_price - start_price) / start_price) * 100
                market_move = evaluator._classify_market_move(
                    benchmark,
                    horizon,
                    market_return,
                )
                outcome = evaluator._classify_agent_outcome(signal, market_move)

                position = {"bullish": 1.0, "neutral": 0.0, "bearish": -1.0}[signal]
                gross_directional_return = market_return * position
                sample["horizons"][horizon] = {
                    "target_date": target_date.isoformat(),
                    "gross_directional_return_pct": round(gross_directional_return, 4),
                    "future_date": future_date.isoformat(),
                    "benchmark_return_pct": round(market_return, 4),
                    "market_move": market_move,
                    "outcome": outcome,
                }

                bucket = buckets[agent_name][horizon]
                bucket["evaluated"] += 1
                bucket["correct"] += int(outcome == "correct")
                bucket["incorrect"] += int(outcome == "incorrect")
                if signal in {"bullish", "bearish"}:
                    bucket["directional_evaluated"] += 1
                    bucket["thresholded_directional_correct"] += int(outcome == "correct")
                    if market_return != 0:
                        bucket["directional_scored"] += 1
                        direction_correct = (
                            signal == "bullish" and market_return > 0
                        ) or (
                            signal == "bearish" and market_return < 0
                        )
                        bucket["directional_correct"] += int(direction_correct)
                bucket["avg_score_sum"] += sample["score"]
                bucket["avg_confidence_sum"] += sample["confidence"]
                bucket["benchmark_return_sum"] += market_return
                bucket["gross_directional_return_sum"] += gross_directional_return
                bucket[f"{signal}_signals"] += 1

            samples.append(sample)

    btc_close = _close_series(histories.get("BTC-USD"))

    for signal_date in history_dates[first_signal_index:]:
        for agent_name, agent in headline_agents.items():
            headline_data = headlines_as_of(historical_headlines, agent_name, signal_date)
            if not headline_data:
                continue
            result = agent.analyze(headline_data)
            signal = str(result.get("signal", "neutral")).lower()
            if signal not in {"bullish", "neutral", "bearish"}:
                continue
            headline_signal_dates[agent_name].add(signal_date.isoformat())
            score = float(result.get("score", 0.5))
            confidence = float(result.get("confidence", 0.0))

            if agent_name == "geopolitical":
                evidence = result.get("evidence")
                if not isinstance(evidence, dict):
                    evidence = {}
                geopolitical_signal_diagnostics.append(
                    _geopolitical_signal_diagnostic(
                        signal_date,
                        signal,
                        score,
                        confidence,
                        evidence,
                        headline_data,
                    )
                )
                geopolitical_signal_counts[signal] += 1
                prediction = _geopolitical_prediction(signal)
                for horizon, days_forward in horizon_days.items():
                    target = _future_risk_target(histories, signal_date, days_forward)
                    if target is not None:
                        headline_geopolitical_risk_records[horizon].append({
                            "signal_date": signal_date.isoformat(),
                            "horizon": horizon,
                            "signal": signal,
                            "prediction": prediction,
                            "score": score,
                            "confidence": confidence,
                            "target": target,
                        })
                continue

            # Financial-news sentiment is evaluated against the broad equity market.
            benchmark = "SPY"
            benchmark_close = spy_close
            for horizon, days_forward in horizon_days.items():
                future = _price_on_or_after(benchmark_close, signal_date + timedelta(days=days_forward))
                start_price = _price_on_or_before(benchmark_close, signal_date)
                if future is None or start_price is None or start_price <= 0:
                    continue
                market_return = (future[0] / start_price - 1) * 100
                market_move = evaluator._classify_market_move(benchmark, horizon, market_return)
                outcome = evaluator._classify_agent_outcome(signal, market_move)
                bucket = headline_buckets[agent_name][horizon]
                bucket["evaluated"] += 1
                bucket["correct"] += int(outcome == "correct")
                bucket["incorrect"] += int(outcome == "incorrect")
                if signal in {"bullish", "bearish"}:
                    bucket["directional_evaluated"] += 1
                    bucket["thresholded_directional_correct"] += int(outcome == "correct")
                    if market_return != 0:
                        bucket["directional_scored"] += 1
                        bucket["directional_correct"] += int((signal == "bullish" and market_return > 0) or (signal == "bearish" and market_return < 0))
                bucket["avg_score_sum"] += score
                bucket["avg_confidence_sum"] += confidence
                bucket["benchmark_return_sum"] += market_return
                bucket["gross_directional_return_sum"] += market_return * (1 if signal == "bullish" else -1 if signal == "bearish" else 0)
                bucket[signal + "_signals"] += 1
                headline_samples[agent_name].append({
                    "signal_date": signal_date.isoformat(),
                    "agent": agent_name,
                    "horizon": horizon,
                    "signal": signal,
                    "score": score,
                    "confidence": confidence,
                    "benchmark": benchmark,
                    "benchmark_return_pct": round(market_return, 4),
                    "market_move": market_move,
                    "outcome": outcome,
                })

    for signal_date in history_dates[first_signal_index:]:
        derivative_input = build_historical_derivatives_snapshot(
            derivative_history,
            signal_date,
        )
        if derivative_input is None:
            continue
        derivative_result = derivative_agent.analyze(derivative_input)
        signal = str(derivative_result.get("signal", "neutral")).lower()
        if signal not in {"bullish", "neutral", "bearish"}:
            continue
        derivative_signal_dates.add(signal_date.isoformat())
        score = float(derivative_result.get("score", 0.5))
        confidence = float(derivative_result.get("confidence", 0.0))

        for horizon, days_forward in horizon_days.items():
            target_date = signal_date + timedelta(days=days_forward)
            future = _price_on_or_after(btc_close, target_date)
            start_price = _price_on_or_before(btc_close, signal_date)
            if future is None or start_price is None or start_price <= 0:
                continue
            future_price, future_date = future
            market_return = (future_price / start_price - 1) * 100
            market_move = evaluator._classify_market_move(
                "BTC-USD",
                horizon,
                market_return,
            )
            outcome = evaluator._classify_agent_outcome(signal, market_move)
            position = {"bullish": 1.0, "neutral": 0.0, "bearish": -1.0}[signal]
            bucket = derivative_buckets[horizon]
            bucket["evaluated"] += 1
            bucket["correct"] += int(outcome == "correct")
            bucket["incorrect"] += int(outcome == "incorrect")
            if signal in {"bullish", "bearish"}:
                bucket["directional_evaluated"] += 1
                bucket["thresholded_directional_correct"] += int(outcome == "correct")
                if market_return != 0:
                    bucket["directional_scored"] += 1
                    direction_correct = (
                        signal == "bullish" and market_return > 0
                    ) or (
                        signal == "bearish" and market_return < 0
                    )
                    bucket["directional_correct"] += int(direction_correct)
            bucket["avg_score_sum"] += score
            bucket["avg_confidence_sum"] += confidence
            bucket["benchmark_return_sum"] += market_return
            bucket["gross_directional_return_sum"] += market_return * position
            bucket[f"{signal}_signals"] += 1
            derivative_samples.append({
                "signal_date": signal_date.isoformat(),
                "agent": "derivatives",
                "benchmark": "BTC-USD",
                "horizon": horizon,
                "signal": signal,
                "score": score,
                "confidence": confidence,
                "future_date": future_date.isoformat(),
                "benchmark_return_pct": round(market_return, 4),
                "market_move": market_move,
                "outcome": outcome,
            })

    btc_close = _close_series(histories.get("BTC-USD"))
    for signal_date in history_dates[first_signal_index:]:
        data = _historical_onchain_snapshot(onchain_history, signal_date)
        if data is None:
            continue
        result = onchain_agent.analyze(data)
        signal = str(result.get("signal", "neutral")).lower()
        onchain_signal_dates.add(signal_date.isoformat())
        score = float(result.get("score", 0.5))
        confidence = float(result.get("confidence", 0.0))
        for horizon, days_forward in horizon_days.items():
            future = _price_on_or_after(btc_close, signal_date + timedelta(days=days_forward))
            start_price = _price_on_or_before(btc_close, signal_date)
            if future is None or start_price is None or start_price <= 0:
                continue
            market_return = (future[0] / start_price - 1) * 100
            market_move = evaluator._classify_market_move("BTC-USD", horizon, market_return)
            outcome = evaluator._classify_agent_outcome(signal, market_move)
            bucket = onchain_buckets[horizon]
            bucket["evaluated"] += 1
            bucket["correct"] += int(outcome == "correct")
            bucket["incorrect"] += int(outcome == "incorrect")
            if signal in {"bullish", "bearish"}:
                bucket["directional_evaluated"] += 1
                bucket["thresholded_directional_correct"] += int(outcome == "correct")
                if market_return != 0:
                    bucket["directional_scored"] += 1
                    bucket["directional_correct"] += int((signal == "bullish" and market_return > 0) or (signal == "bearish" and market_return < 0))
            bucket["avg_score_sum"] += score
            bucket["avg_confidence_sum"] += confidence
            bucket["benchmark_return_sum"] += market_return
            bucket["gross_directional_return_sum"] += market_return * (1 if signal == "bullish" else -1 if signal == "bearish" else 0)
            bucket[f"{signal}_signals"] += 1
            onchain_samples.append({"signal_date": signal_date.isoformat(), "horizon": horizon, "signal": signal, "score": score, "outcome": outcome, "benchmark_return_pct": round(market_return, 4)})

    agent_results = {}
    for agent_name, horizons in buckets.items():
        finished = {horizon: _finish_bucket(bucket) for horizon, bucket in horizons.items()}
        available = [
            (evaluator.horizon_weights[horizon], result["accuracy_pct"])
            for horizon, result in finished.items()
            if result["accuracy_pct"] is not None
        ]
        weight_total = sum(weight for weight, _ in available)
        weighted_accuracy = (
            sum(weight * accuracy for weight, accuracy in available) / weight_total
            if weight_total
            else None
        )
        benchmark_close = _close_series(histories.get(AGENT_BENCHMARKS[agent_name]))
        agent_results[agent_name] = {
            "benchmark": AGENT_BENCHMARKS[agent_name],
            "weighted_accuracy_pct": round(weighted_accuracy, 2) if weighted_accuracy is not None else None,
            "horizons": finished,
            "non_overlapping": {
                horizon: _non_overlapping_summary(
                    samples,
                    agent_name,
                    horizon,
                    benchmark_close,
                    cost_bps_per_side,
                )
                for horizon in horizon_days
            },
        }

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "exploratory_historical_backtest",
        "period_requested": period,
        "assumptions": {
            "cost_bps_per_side": cost_bps_per_side,
            "cost_note": "Applied at each position entry and exit; default is zero because actual venue costs were not provided.",
        },
        "source": SOURCE_NAME,
        "signal_dates": len(signal_dates),
        "agents_included": list(agent_instances) + ["onchain", "risk"] + (["derivatives"] if derivative_samples else []) + (["news"] if headline_samples["news"] else []) + (["geopolitical"] if any(headline_geopolitical_risk_records.values()) else []),
        "agents_excluded": {
        },
        "methodology": {
            "walk_forward": "Each signal uses data dated on or before signal_date; outcomes use later benchmark closes.",
            "thresholds": "Uses the same SPY/BTC-USD movement thresholds as evaluation.py.",
            "overlap_warning": "Daily 7d and 30d forward windows overlap; samples are exploratory and not independent.",
            "gross_directional_return": "Bullish applies +1x benchmark return, bearish applies -1x, and neutral applies 0x; excludes fees, slippage, funding, sizing, and portfolio constraints. Overlapping horizons are not an investable compounded return.",
            "directional_accuracy": "Directional sign accuracy compares bullish/bearish signals with the sign of the benchmark return and ignores exactly zero returns. Thresholded directional accuracy preserves the evaluation.py three-class thresholds. Directional coverage is the share of all evaluated signals that are bullish/bearish.",
            "selection_bias": "Current ticker universe is replayed over historical data and may contain survivorship bias.",
            "scope": "This replay does not alter live signal_history.json or the live leaderboard.",
        },
        "agents": agent_results,
        "news_agents": {"news": {
            "benchmark": "SPY",
            "signal_dates": len(headline_signal_dates["news"]),
            "horizons": {h: _finish_bucket(v) for h, v in headline_buckets["news"].items()},
            "samples": headline_samples["news"],
        }},
        "geopolitical_agent": {
            "signal_dates": len(headline_signal_dates["geopolitical"]),
            "signal_counts": geopolitical_signal_counts,
            "signal_diagnostics": geopolitical_signal_diagnostics,
            "target_definition": "Forward cross-asset realized risk using _future_risk_target; bearish geopolitical signal predicts high risk, while neutral/bullish predicts low risk. Exploratory proxy target, not a causal geopolitical label.",
            "horizons": {h: _risk_horizon_summary(rows) for h, rows in headline_geopolitical_risk_records.items()},
            "samples": [row for rows in headline_geopolitical_risk_records.values() for row in rows],
        },
        "headline_archive": historical_headlines.get("coverage", {}),
        "onchain_agent": {"source": onchain_history.get("source"), "error": onchain_history.get("error"), "signal_dates": len(onchain_signal_dates), "horizons": {h: _finish_bucket(v) for h, v in onchain_buckets.items()}, "samples": onchain_samples},
        "derivatives_agent": {
            "benchmark": "BTC-USD",
            "data_coverage": derivative_history.get("coverage", {}),
            "signal_dates_with_complete_funding_and_open_interest": len(derivative_signal_dates),
            "limitations": "Funding is replayed over the requested period. Open-interest inputs are used only where both BTC and ETH have complete hourly and 24-hour history; missing OI is never filled with zero.",
            "horizons": {horizon: _finish_bucket(bucket) for horizon, bucket in derivative_buckets.items()},
            "samples": derivative_samples,
        },
        "risk_agent": {"target_definition": "Future realized cross-asset volatility and maximum drawdown over each horizon; signal uses only the prior 90 calendar days.", "horizons": {h: _risk_horizon_summary(rows) for h, rows in risk_records.items()}, "samples": [row for rows in risk_records.values() for row in rows]},
        "samples": samples,
    }


def main():
    parser = argparse.ArgumentParser(description="Run historical walk-forward replay for price-based agents.")
    parser.add_argument("--period", default="2y", help="Yahoo Finance history period, for example 1y or 2y.")
    parser.add_argument(
        "--cost-bps-per-side",
        type=float,
        default=0.0,
        help="Estimated cost in basis points for each entry or exit (default: 0).",
    )
    args = parser.parse_args()

    result = run_backtest(
        period=args.period,
        cost_bps_per_side=args.cost_bps_per_side,
    )
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_FILE.write_text(
        json.dumps(_safe_json(result), indent=2, ensure_ascii=False, allow_nan=False),
        encoding="utf-8",
    )

    print("HISTORICAL WALK-FORWARD BACKTEST")
    print(f"Period: {result['period_requested']} · signal dates: {result['signal_dates']}")
    for agent_name, agent_result in result["agents"].items():
        print(f"\n{agent_name.upper()} | benchmark={agent_result['benchmark']} | weighted accuracy={agent_result['weighted_accuracy_pct']}")
        for horizon, stats in agent_result["horizons"].items():
            non_overlapping = agent_result["non_overlapping"][horizon]
            print(
                f"    non-overlap · trades={non_overlapping['trades']} · "
                f"net win rate={non_overlapping['net_win_rate_pct']}% · "
                f"strategy gross/net={non_overlapping['compounded_gross_return_pct']}%/"
                f"{non_overlapping['compounded_net_return_pct']}% · "
                f"benchmark same windows={non_overlapping['benchmark_compounded_gross_return_pct']}% · "
                f"net excess={non_overlapping['net_excess_vs_benchmark_pct_points']} pp · "
                f"max daily-close drawdown={non_overlapping['max_drawdown_pct']}%"
            )
            print(
                f"  {horizon.upper():3} · n={stats['evaluated']} · "
                f"accuracy={stats['accuracy_pct']}% · "
                f"avg benchmark return={stats['average_benchmark_return_pct']}% · "
                f"avg gross directional return={stats['average_gross_directional_return_pct']}% · "
                f"directional coverage={stats['directional_coverage_pct']}% · "
                f"direction hit rate={stats['directional_accuracy_pct']}% · "
                f"thresholded directional accuracy={stats['thresholded_directional_accuracy_pct']}%"
            )
    print("\nNEWS + GEOPOLITICAL AGENTS | historical headlines")
    coverage = result["headline_archive"]
    print(
        "  Headline source: {} · {} to {} · errors={} · truncated days={}/{} · truncated queries={}/{} · unique articles news/geo={}/{}".format(
            coverage.get("source"),
            coverage.get("effective_start"),
            coverage.get("effective_end"),
            len(coverage.get("errors", {})),
            len(coverage.get("truncated_days", [])),
            coverage.get("effective_days", 0),
            coverage.get("truncated_query_count", len(coverage.get("truncated_queries", []))),
            coverage.get("total_queries", 0),
            coverage.get("unique_articles_by_agent", {}).get("news", 0),
            coverage.get("unique_articles_by_agent", {}).get("geopolitical", 0),
        )
    )
    print("  Coverage limit: {}".format(coverage.get("coverage_type")))
    for agent_name, agent_stats in result["news_agents"].items():
        print("  {} | benchmark={} · dates={}".format(
            agent_name.upper(), agent_stats["benchmark"], agent_stats["signal_dates"]
        ))
        for horizon, stats in agent_stats["horizons"].items():
            signals = stats["signals"]
            print(
                "    {} · n={} · accuracy={}% · direction hit={}% (n={}) · signals bull/neutral/bear={}/{}/{}".format(
                    horizon.upper(),
                    stats["evaluated"],
                    stats["accuracy_pct"],
                    stats["directional_accuracy_pct"],
                    stats["directional_scored_count"],
                    signals["bullish"],
                    signals["neutral"],
                    signals["bearish"],
                )
            )
    geo = result["geopolitical_agent"]
    print("  GEOPOLITICAL | dates={} · signal counts bull/neutral/bear={}/{}/{}".format(
        geo["signal_dates"],
        geo["signal_counts"]["bullish"],
        geo["signal_counts"]["neutral"],
        geo["signal_counts"]["bearish"],
    ))
    print("    Target: {}".format(geo["target_definition"]))
    for diagnostic in geo.get("signal_diagnostics", [])[:3]:
        evidence = diagnostic["evidence"]
        title_sample = " | ".join(diagnostic["headline_titles_sample"][:4])
        matched = evidence.get("matched_headline_samples", [])[:4]
        matched_sample = " | ".join(
            "{} [{}]".format(
                item["title"],
                ", ".join(
                    term
                    for terms in item["matched_terms"].values()
                    for term in terms
                ),
            )
            for item in matched
        )
        print(
            "    diagnostic · {} · {} score={} · escalation/de-escalation={}/{} · energy={} · balance={} · headlines={}".format(
                diagnostic["signal_date"],
                diagnostic["signal"],
                diagnostic["score"],
                evidence.get("escalation_headlines"),
                evidence.get("deescalation_headlines"),
                evidence.get("energy_risk_score"),
                evidence.get("geopolitical_balance"),
                title_sample,
            )
        )
        if matched_sample:
            print("      matched headlines · {}".format(matched_sample))
    for horizon, stats in geo["horizons"].items():
        print(
            "    {} · n={} · risk accuracy={}% · baseline={}% · balanced={}% · predicted/actual high risk={}/{}".format(
                horizon.upper(),
                stats["evaluated"],
                stats["accuracy_pct"],
                stats["majority_class_baseline_accuracy_pct"],
                stats["balanced_accuracy_pct"],
                stats["predicted_high_risk_count"],
                stats["high_risk_count"],
            )
        )
    print("\nON-CHAIN AGENT | historical BTC data")
    print(f"  source={result['onchain_agent']['source']} · signal dates={result['onchain_agent']['signal_dates']}")
    if result["onchain_agent"]["error"]:
        print(f"  data error · {result['onchain_agent']['error']}")
    for horizon, stats in result["onchain_agent"]["horizons"].items():
        print(f"  {horizon.upper():3} · n={stats['evaluated']} · accuracy={stats['accuracy_pct']}% · directional hit={stats['directional_accuracy_pct']}%")
    print("\nDERIVATIVES AGENT | Binance funding + open interest")
    for horizon, stats in result["derivatives_agent"]["horizons"].items():
        print(f"  {horizon.upper():3} · n={stats['evaluated']} · accuracy={stats['accuracy_pct']}% · directional hit={stats['directional_accuracy_pct']}%")
    derivatives_coverage = result["derivatives_agent"]["data_coverage"]
    print(f"  OI records · BTC={derivatives_coverage.get('open_interest_records', {}).get('BTCUSDT', 0)} · ETH={derivatives_coverage.get('open_interest_records', {}).get('ETHUSDT', 0)} · lookback={derivatives_coverage.get('open_interest_query_lookback_days')}d")
    for source_name, error in derivatives_coverage.get("errors", {}).items():
        print(f"  data error · {source_name}: {error}")
    print("\nRISK AGENT | forward risk-state classification")
    for horizon, stats in result["risk_agent"]["horizons"].items():
        print(f"  {horizon.upper():3} · n={stats['evaluated']} · accuracy={stats['accuracy_pct']}% · baseline={stats.get('majority_class_baseline_accuracy_pct')}% · balanced={stats.get('balanced_accuracy_pct')}% · high-risk targets={stats['high_risk_count']}")
    print(f"\nSaved: {OUTPUT_FILE}")
    print("Exploratory historical replay only; it does not change the live leaderboard.")


if __name__ == "__main__":
    main()
