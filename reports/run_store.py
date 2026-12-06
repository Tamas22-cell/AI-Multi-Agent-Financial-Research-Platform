"""Persist research reports and job status in SQLite or PostgreSQL.

SQLite remains the default for local development. Set DATABASE_URL to use a
managed PostgreSQL database in hosted environments.
"""
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

try:
    import psycopg
    from psycopg.types.json import Jsonb
except ImportError:  # PostgreSQL is optional for local SQLite-only installs.
    psycopg = None
    Jsonb = None


DEFAULT_DB_FILENAME = "research_runs.sqlite3"
POSTGRES_ADVISORY_LOCK_ID = 730015


class RunAlreadyExists(Exception):
    """Raised when a report with the same run ID is already stored."""


class ResearchRunStore:
    def __init__(self, path=None, database_url=None):
        self.database_url = database_url or os.getenv("DATABASE_URL")
        self.path = Path(path or Path("reports/output") / DEFAULT_DB_FILENAME)

    @staticmethod
    def _to_utc_datetime(value):
        if isinstance(value, datetime):
            timestamp = value
        else:
            timestamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)
        return timestamp.astimezone(timezone.utc)

    @contextmanager
    def _connection(self):
        if self.database_url:
            if psycopg is None:
                raise RuntimeError(
                    "DATABASE_URL is set, but psycopg is not installed. "
                    "Install requirements.txt."
                )
            connection = psycopg.connect(self.database_url)
            backend = "postgres"
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(self.path, timeout=10)
            backend = "sqlite"

        try:
            yield connection, backend
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def initialize(self):
        with self._connection() as (connection, backend):
            if backend == "postgres":
                connection.execute("""
                    CREATE TABLE IF NOT EXISTS research_runs (
                        run_id TEXT PRIMARY KEY NOT NULL,
                        generated_at TIMESTAMPTZ NOT NULL,
                        report_json JSONB NOT NULL
                    )
                """)
                index_exists = connection.execute("""
                    SELECT EXISTS (
                        SELECT 1
                        FROM pg_indexes
                        WHERE schemaname = current_schema()
                          AND tablename = 'research_runs'
                          AND indexname = 'research_runs_generated_at'
                    )
                """).fetchone()[0]
                if not index_exists:
                    connection.execute("""
                        CREATE INDEX research_runs_generated_at
                        ON research_runs (generated_at DESC, run_id DESC)
                    """)
                connection.execute("""
                    CREATE TABLE IF NOT EXISTS research_jobs (
                        run_id TEXT PRIMARY KEY NOT NULL,
                        status TEXT NOT NULL,
                        updated_at TIMESTAMPTZ NOT NULL,
                        error TEXT
                    )
                """)
            else:
                connection.execute("""
                    CREATE TABLE IF NOT EXISTS research_runs (
                        run_id TEXT PRIMARY KEY NOT NULL,
                        generated_at TEXT NOT NULL,
                        report_json TEXT NOT NULL
                    )
                """)
                connection.execute("""
                    CREATE INDEX IF NOT EXISTS research_runs_generated_at
                    ON research_runs (generated_at DESC, run_id DESC)
                """)
                connection.execute("""
                    CREATE TABLE IF NOT EXISTS research_jobs (
                        run_id TEXT PRIMARY KEY NOT NULL,
                        status TEXT NOT NULL,
                        updated_at TEXT NOT NULL,
                        error TEXT
                    )
                """)
                connection.execute("PRAGMA user_version = 1")

    def save(self, *, run_id, generated_at, report_json):
        self.initialize()
        try:
            with self._connection() as (connection, backend):
                if backend == "postgres":
                    connection.execute(
                        """INSERT INTO research_runs
                           (run_id, generated_at, report_json)
                           VALUES (%s, %s, %s)""",
                        (
                            run_id,
                            self._to_utc_datetime(generated_at),
                            Jsonb(json.loads(report_json)),
                        ),
                    )
                else:
                    connection.execute(
                        """INSERT INTO research_runs
                           (run_id, generated_at, report_json)
                           VALUES (?, ?, ?)""",
                        (run_id, generated_at, report_json),
                    )
        except Exception as error:
            is_duplicate = isinstance(error, sqlite3.IntegrityError)
            if psycopg is not None:
                is_duplicate = is_duplicate or isinstance(
                    error, psycopg.errors.UniqueViolation
                )
            if is_duplicate:
                raise RunAlreadyExists(run_id) from error
            raise

    def get(self, run_id):
        return self._get_report("WHERE run_id = ?", (run_id,))

    def latest(self):
        return self._get_report("ORDER BY generated_at DESC, run_id DESC LIMIT 1")

    def _get_report(self, clause, parameters=()):
        if not self.database_url and not self.path.is_file():
            return None
        self.initialize()
        with self._connection() as (connection, backend):
            placeholder = "%s" if backend == "postgres" else "?"
            sql = (
                "SELECT report_json FROM research_runs "
                + clause.replace("?", placeholder)
            )
            row = connection.execute(sql, parameters).fetchone()
        if row is None:
            return None
        value = row[0]
        return json.loads(value) if isinstance(value, str) else value

    def list_recent(self, limit=20):
        if not self.database_url and not self.path.is_file():
            return []
        self.initialize()
        with self._connection() as (connection, backend):
            placeholder = "%s" if backend == "postgres" else "?"
            rows = connection.execute(
                """SELECT run_id, generated_at FROM research_runs
                   ORDER BY generated_at DESC, run_id DESC LIMIT """
                + placeholder,
                (limit,),
            ).fetchall()
        return [
            {
                "run_id": run_id,
                "generated_at": timestamp.isoformat()
                if hasattr(timestamp, "isoformat")
                else timestamp,
            }
            for run_id, timestamp in rows
        ]

    def create_job_if_idle(self, *, run_id, updated_at):
        self.initialize()
        with self._connection() as (connection, backend):
            if backend == "postgres":
                connection.execute(
                    "SELECT pg_advisory_xact_lock(%s)",
                    (POSTGRES_ADVISORY_LOCK_ID,),
                )
                placeholder = "%s"
                timestamp = self._to_utc_datetime(updated_at)
            else:
                connection.execute("BEGIN IMMEDIATE")
                placeholder = "?"
                timestamp = updated_at
            active = connection.execute(
                """SELECT run_id FROM research_jobs
                   WHERE status IN ('queued', 'running') LIMIT 1"""
            ).fetchone()
            if active:
                return active[0]
            connection.execute(
                """INSERT INTO research_jobs (run_id, status, updated_at)
                   VALUES (""" + placeholder + ", 'queued', " + placeholder + ")",
                (run_id, timestamp),
            )
        return None

    def update_job(self, run_id, status, updated_at, error=None):
        self.initialize()
        with self._connection() as (connection, backend):
            placeholder = "%s" if backend == "postgres" else "?"
            timestamp = (
                self._to_utc_datetime(updated_at)
                if backend == "postgres"
                else updated_at
            )
            connection.execute(
                """UPDATE research_jobs
                   SET status = """ + placeholder + ", updated_at = " + placeholder
                + ", error = " + placeholder + " WHERE run_id = " + placeholder,
                (status, timestamp, error, run_id),
            )

    def get_job(self, run_id):
        self.initialize()
        with self._connection() as (connection, backend):
            placeholder = "%s" if backend == "postgres" else "?"
            row = connection.execute(
                """SELECT status, updated_at, error FROM research_jobs
                   WHERE run_id = """ + placeholder,
                (run_id,),
            ).fetchone()
        if row is None:
            return None
        updated_at = row[1].isoformat() if hasattr(row[1], "isoformat") else row[1]
        return {
            "run_id": run_id,
            "status": row[0],
            "updated_at": updated_at,
            "error": row[2],
        }

    def fail_active_jobs(self, *, updated_at, error="Worker restarted"):
        self.initialize()
        with self._connection() as (connection, backend):
            placeholder = "%s" if backend == "postgres" else "?"
            timestamp = (
                self._to_utc_datetime(updated_at)
                if backend == "postgres"
                else updated_at
            )
            connection.execute(
                """UPDATE research_jobs
                   SET status = 'failed', updated_at = """ + placeholder
                + ", error = " + placeholder
                + " WHERE status IN ('queued', 'running')",
                (timestamp, error),
            )
