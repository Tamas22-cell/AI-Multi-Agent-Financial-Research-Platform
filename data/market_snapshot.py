"""Build the dashboard snapshot from evidence already collected by the agents."""

from math import isfinite


INSTRUMENTS = (
    ("crypto", "BTC", "BTC-USD", "Bitcoin"),
    ("crypto", "ETH", "ETH-USD", "Ethereum"),
    ("stock", "GOOGL", "GOOGL", "Alphabet"),
    ("stock", "NVDA", "NVDA", "NVIDIA"),
    ("stock", "AAPL", "AAPL", "Apple"),
    ("stock", "COPX", "COPX", "Copper miners ETF"),
    ("stock", "GLDM", "GLDM", "Gold ETF"),
    ("stock", "URA", "URA", "Uranium and nuclear ETF"),
    ("stock", "XLE", "XLE", "Oil and gas companies ETF"),
    ("stock", "USO", "USO", "Crude oil futures ETF"),
    ("stock", "SPCX", "SPCX", "SpaceX"),
)


def build_market_snapshot(agents):
    evidence_by_agent = {
        agent["agent"]: agent["evidence"]
        for agent in agents
        if isinstance(agent.get("evidence"), dict) and "agent" in agent
    }
    snapshot = []
    for agent_name, evidence_key, symbol, label in INSTRUMENTS:
        quote = evidence_by_agent.get(agent_name, {}).get(evidence_key, {})
        price = quote.get("price")
        available = (
            type(price) in (float, int) and isfinite(price) and price > 0
            and bool(quote.get("source")) and bool(quote.get("as_of"))
        )
        snapshot.append({
            "symbol": symbol,
            "label": label,
            "currency": "USD",
            "interval": "1d",
            "price": price if available else None,
            "source": quote["source"] if available else None,
            "as_of": quote["as_of"] if available else None,
            "freshness": quote.get("freshness", "unknown") if available else "unavailable",
        })
    return snapshot
