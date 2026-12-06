import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from reports.run_store import ResearchRunStore, RunAlreadyExists


class ResearchRunStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.database_path = Path(self.temp_dir.name) / "runs.sqlite3"
        with patch("reports.run_store.os.getenv", return_value=""):
            self.store = ResearchRunStore(path=self.database_path)

    def test_report_round_trip_and_duplicate_protection(self):
        payload = {"run_id": "run-1", "report": {"decision": "HOLD"}}
        serialized = json.dumps(payload)

        self.store.save(
            run_id="run-1",
            generated_at="2026-12-06T09:00:00+00:00",
            report_json=serialized,
        )

        self.assertEqual(self.store.get("run-1"), payload)
        self.assertEqual(self.store.latest(), payload)
        self.assertEqual(self.store.list_recent()[0]["run_id"], "run-1")
        with self.assertRaises(RunAlreadyExists):
            self.store.save(
                run_id="run-1",
                generated_at="2026-12-06T09:00:00+00:00",
                report_json=serialized,
            )

    def test_only_one_active_job_and_status_updates_persist(self):
        now = "2026-12-06T09:00:00+00:00"
        self.assertIsNone(self.store.create_job_if_idle(run_id="run-1", updated_at=now))
        self.assertEqual(
            self.store.create_job_if_idle(run_id="run-2", updated_at=now),
            "run-1",
        )
        self.store.update_job("run-1", "running", now)
        self.assertEqual(self.store.get_job("run-1")["status"], "running")

        self.store.fail_active_jobs(updated_at=now, error="Worker restarted")
        job = self.store.get_job("run-1")
        self.assertEqual(job["status"], "failed")
        self.assertEqual(job["error"], "Worker restarted")


if __name__ == "__main__":
    unittest.main()
