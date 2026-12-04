"""Persist completed research reports in the local SQLite database."""

import sqlite3
from contextlib import closing
from pathlib import Path


DEFAULT_DB_FILENAME = "research_runs.sqlite3"


class ResearchRunStore:
    def __init__(self, path):
        self.path = Path(path)

    def save(self, *, run_id, generated_at, report_json):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=10)) as connection:
            with connection:
                # Take the write lock before reading or changing the schema version.
                connection.execute("BEGIN IMMEDIATE")
                version = connection.execute("PRAGMA user_version").fetchone()[0]
                if version == 0:
                    connection.execute("""
                        CREATE TABLE research_runs (
                            run_id TEXT PRIMARY KEY NOT NULL,
                            generated_at TEXT NOT NULL,
                            report_json TEXT NOT NULL
                        )
                    """)
                    connection.execute("""
                        CREATE INDEX research_runs_generated_at
                        ON research_runs (generated_at DESC, run_id DESC)
                    """)
                    connection.execute("PRAGMA user_version = 1")
                elif version != 1:
                    raise RuntimeError(f"Unsupported research database schema version: {version}")

                connection.execute(
                    "INSERT INTO research_runs (run_id, generated_at, report_json) VALUES (?, ?, ?)",
                    (run_id, generated_at, report_json),
                )
