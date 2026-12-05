"""SpaceX market and headline monitor; never votes in market consensus."""

from math import isfinite
import re

from data.spacex_news import get_spacex_news


THEMES = {
    "starlink": ("starlink", "satellite internet", "direct-to-cell"),
    "launches": ("launch", "starship", "falcon", "mission", "rocket"),
    "nasa": ("nasa", "artemis", "international space station", "iss"),
    "defense_contracts": ("defense", "defence", "space force", "pentagon", "military contract"),
}


class SpaceXAgent:
    """Summarize SPCX daily momentum and classify SpaceX headline topics."""

    def analyze(self, data=None, news=None):
        data = {} if data is None else data
        quote = data.get("SPCX")
        valid_quote = (
            isinstance(quote, dict)
            and _valid_number(quote.get("price"))
            and _valid_number(quote.get("change_pct"))
            and _valid_number(quote.get("change_7d_pct"))
        )
        news_payload = get_spacex_news() if news is None else news
        headlines = news_payload.get("items", []) if isinstance(news_payload, dict) else []
        headline_texts = [
            str(item.get("title", ""))
            for item in headlines
            if isinstance(item, dict) and item.get("title")
        ]
        theme_counts = {
            theme: sum(
                any(term in _normalized(title) for term in terms)
                for title in headline_texts
            )
            for theme, terms in THEMES.items()
        }

        if valid_quote:
            momentum = 0.30 * quote["change_pct"] + 0.70 * quote["change_7d_pct"] / 7.0
            score = min(0.80, max(0.20, 0.50 + momentum / 5.0))
            signal = "bullish" if score >= 0.55 else "bearish" if score <= 0.45 else "neutral"
            price_text = (
                f"SPCX momentum: 1-day {quote['change_pct']:+.2f}%, "
                f"7-day {quote['change_7d_pct']:+.2f}%."
            )
            confidence = 0.50
            if quote.get("freshness") == "fresh":
                confidence += 0.10
        else:
            momentum = 0.0
            score = 0.50
            signal = "neutral"
            price_text = "SPCX price history is unavailable."
            confidence = 0.25

        if headline_texts:
            confidence += 0.10
        summary = (
            f"{price_text} {len(headline_texts)} recent headlines classified by topic "
            f"(Starlink {theme_counts['starlink']}, launches {theme_counts['launches']}, "
            f"NASA {theme_counts['nasa']}, defense {theme_counts['defense_contracts']}). "
            "Headline tags are context only; they do not imply causal price impact."
        )

        risks = []
        if not valid_quote:
            risks.append("SPCX price data unavailable")
        if not headline_texts:
            risks.append("No recent SpaceX headlines available")
        if valid_quote and signal == "bearish":
            risks.append("SPCX shows negative short-term momentum")

        evidence = {
            "SPCX": quote if valid_quote else {"status": "unavailable"},
            "headline_themes": theme_counts,
            "headline_count": len(headline_texts),
            "news_source": news_payload.get("source", "unknown") if isinstance(news_payload, dict) else "unknown",
            "news_status": news_payload.get("status", "unavailable") if isinstance(news_payload, dict) else "unavailable",
            "_news_payload": news_payload if isinstance(news_payload, dict) else {"status": "unavailable", "items": []},
        }
        return {
            "agent": "spacex",
            "signal": signal,
            "score": round(score, 2),
            "confidence": round(min(confidence, 0.75), 2),
            "summary": summary,
            "risks": risks,
            "evidence": evidence,
            "role": "monitor_only",
            "contributes_to_consensus": False,
        }


def _valid_number(value):
    return type(value) in (int, float) and isfinite(value)


def _normalized(text):
    return re.sub(r"\s+", " ", text.casefold())
