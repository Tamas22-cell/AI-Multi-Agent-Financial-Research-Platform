"""Monitor momentum across copper, gold, uranium, and oil ETFs."""

from math import isfinite


ETF_LABELS = {
    "COPX": "copper miners",
    "GLDM": "gold",
    "URA": "uranium and nuclear",
    "XLE": "oil and gas equities",
    "USO": "crude oil futures",
}


class CommoditiesAgent:
    """Summarize ETF price momentum without influencing market consensus."""

    def analyze(self, data=None):
        data = {} if data is None else data
        evidence = {
            symbol: data[symbol]
            for symbol in ETF_LABELS
            if isinstance(data.get(symbol), dict)
            and _valid_number(data[symbol].get("change_pct"))
            and _valid_number(data[symbol].get("change_7d_pct"))
            and _valid_number(data[symbol].get("price"))
        }

        if not evidence:
            return {
                "agent": "commodities",
                "signal": "neutral",
                "score": 0.50,
                "confidence": 0.20,
                "summary": "No usable commodity ETF price data available.",
                "risks": ["Commodity ETF market data unavailable"],
                "evidence": {},
                "role": "monitor_only",
                "contributes_to_consensus": False,
            }

        daily_momentum = {
            symbol: 0.30 * quote["change_pct"]
            + 0.70 * quote["change_7d_pct"] / 7.0
            for symbol, quote in evidence.items()
        }
        average_momentum = sum(daily_momentum.values()) / len(daily_momentum)
        score = min(0.80, max(0.20, 0.50 + average_momentum / 5.0))
        signal = "bullish" if score >= 0.55 else "bearish" if score <= 0.45 else "neutral"

        bullish = sum(value > 0.10 for value in daily_momentum.values())
        bearish = sum(value < -0.10 for value in daily_momentum.values())
        neutral = len(evidence) - bullish - bearish
        average_1d = sum(q["change_pct"] for q in evidence.values()) / len(evidence)
        average_7d = sum(q["change_7d_pct"] for q in evidence.values()) / len(evidence)
        confidence = min(0.75, 0.35 + 0.05 * len(evidence) + 0.10 * abs(bullish - bearish) / len(evidence))

        summary = (
            f"ETF momentum monitor: {len(evidence)}/{len(ETF_LABELS)} instruments; "
            f"mean 1-day move {average_1d:+.2f}%, mean 7-day move {average_7d:+.2f}%. "
            f"Signals: {bullish} positive, {neutral} mixed, {bearish} negative."
        )
        risks = []
        if len(evidence) < len(ETF_LABELS):
            missing = [symbol for symbol in ETF_LABELS if symbol not in evidence]
            risks.append("Missing ETF data: " + ", ".join(missing))
        if signal == "bearish":
            risks.append("Average ETF momentum is negative")
        elif bullish and bearish:
            risks.append("Commodity and energy ETFs show mixed momentum")

        return {
            "agent": "commodities",
            "signal": signal,
            "score": round(score, 2),
            "confidence": round(confidence, 2),
            "summary": summary,
            "risks": risks,
            "evidence": {
                symbol: {
                    **quote,
                    "category": ETF_LABELS[symbol],
                    "momentum_1d_pct": round(daily_momentum[symbol], 3),
                }
                for symbol, quote in evidence.items()
            },
            "role": "monitor_only",
            "contributes_to_consensus": False,
        }


def _valid_number(value):
    return type(value) in (int, float) and isfinite(value)
