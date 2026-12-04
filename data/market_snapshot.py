"""Build the dashboard snapshot from evidence already collected by the agents."""

from math import isfinite


INSTRUMENTS = (
    ("crypto", "BTC", "BTC-USD"),
    ("crypto", "ETH", "ETH-USD"),
    ("stock", "GOOGL", "GOOGL"),
    ("stock", "NVDA", "NVDA"),
    ("stock", "AAPL", "AAPL"),
)


def build_market_snapshot(agents):
    evidence_by_agent = {
        agent["agent"]: agent["evidence"]
        for agent in agents
        if isinstance(agent.get("evidence"), dict) and "agent" in agent
    }
    snapshot = []
    for agent_name, evidence_key, symbol in INSTRUMENTS:
        quote = evidence_by_agent.get(agent_name, {}).get(evidence_key, {})
        price = quote.get("price")
        available = (
            type(price) in (float, int) and isfinite(price) and price > 0
            and bool(quote.get("source")) and bool(quote.get("as_of"))
        )
        snapshot.append({
            "symbol": symbol,
            "currency": "USD",
            "interval": "1d",
            "price": price if available else None,
            "source": quote["source"] if available else None,
            "as_of": quote["as_of"] if available else None,
            "freshness": quote.get("freshness", "unknown") if available else "unavailable",
        })
    return snapshot
