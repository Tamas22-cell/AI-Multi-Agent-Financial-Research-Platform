"""Copy local SQLite research reports into the PostgreSQL database in DATABASE_URL."""
import argparse
import json
import os
import sqlite3
from pathlib import Path

from reports.run_store import ResearchRunStore, RunAlreadyExists


DEFAULT_SOURCE = Path("reports/output/research_runs.sqlite3")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    args = parser.parse_args()

    if not os.getenv("DATABASE_URL"):
        parser.error("Set DATABASE_URL to the target PostgreSQL connection string.")
    if not args.source.is_file():
        parser.error(f"SQLite source database not found: {args.source}")

    store = ResearchRunStore(database_url=os.environ["DATABASE_URL"])
    store.initialize()
    with sqlite3.connect(args.source) as source:
        rows = source.execute(
            """SELECT run_id, generated_at, report_json
               FROM research_runs ORDER BY generated_at, run_id"""
        ).fetchall()

    imported = 0
    skipped = 0
    for run_id, generated_at, report_json in rows:
        try:
            store.save(
                run_id=run_id,
                generated_at=generated_at,
                report_json=report_json,
            )
            imported += 1
        except RunAlreadyExists:
            existing = store.get(run_id)
            if existing != json.loads(report_json):
                raise
            skipped += 1

    print(f"SQLite reports found: {len(rows)}")
    print(f"Imported to PostgreSQL: {imported}")
    print(f"Already present: {skipped}")


if __name__ == "__main__":
    main()
