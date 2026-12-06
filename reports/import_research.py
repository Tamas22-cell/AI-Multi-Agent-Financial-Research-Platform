"""Import archived research report JSON files into the configured run database."""
import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from reports.run_store import DEFAULT_DB_FILENAME, ResearchRunStore, RunAlreadyExists


def import_report(store, path):
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(payload, dict) or not isinstance(payload.get("report"), dict):
        raise ValueError("Expected a JSON research report")
    agents = payload["report"].get("agents")
    if not isinstance(agents, list) or not agents or not all(
        isinstance(agent, dict) for agent in agents
    ):
        raise ValueError("Expected a non-empty agents list")
    timestamp = datetime.fromisoformat(payload["generated_at"])
    timestamp = timestamp.astimezone(timezone.utc).isoformat()
    payload["generated_at"] = timestamp
    fingerprint = json.dumps(payload, sort_keys=True, ensure_ascii=False, allow_nan=False)
    run_id = payload.get("run_id") or hashlib.sha256(fingerprint.encode()).hexdigest()
    if not isinstance(run_id, str):
        raise ValueError("Invalid run ID")
    payload["run_id"] = run_id
    report_json = json.dumps(payload, ensure_ascii=False, allow_nan=False)

    try:
        store.save(run_id=run_id, generated_at=timestamp, report_json=report_json)
    except RunAlreadyExists:
        if store.get(run_id) != payload:
            raise
        return run_id, "already imported"
    return run_id, "imported"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument(
        "--db",
        type=Path,
        default=Path("reports/output") / DEFAULT_DB_FILENAME,
        help="SQLite file path when DATABASE_URL is not set",
    )
    args = parser.parse_args()
    store = ResearchRunStore(args.db)
    for path in args.files:
        try:
            run_id, status = import_report(store, path)
        except (OSError, KeyError, TypeError, ValueError) as error:
            parser.exit(1, f"{path}: {error}\n")
        print(f"{path}: {status} ({run_id})")


if __name__ == "__main__":
    main()
