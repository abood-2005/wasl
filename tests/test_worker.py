"""The worker service (backend/worker.py) and where the background jobs run
(backend/background_jobs.py)."""

import os
import threading
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from backend import background_jobs, main, worker

MIGRATIONS = Path(__file__).resolve().parents[1] / "migration" / "versions"


def jobs():
    """Six pretend jobs, each answering its own stop event."""
    events = [threading.Event() for _ in background_jobs.JOBS]
    starts = [mock.Mock(return_value=event) for event in events]
    return starts, events


class WhereTests(unittest.TestCase):
    def test_the_api_runs_them_unless_told_the_worker_does(self):
        for value, expected in (("", True), ("api", True), ("worker", False), (" Worker ", False)):
            with mock.patch.dict(os.environ, {"BACKGROUND_JOBS": value}):
                self.assertEqual(background_jobs.run_in_api(), expected, value)

    def test_every_job_is_started_and_stopped(self):
        starts, events = jobs()
        with mock.patch.object(background_jobs, "JOBS", tuple(starts)):
            stops = background_jobs.start_all()
        for start in starts:
            start.assert_called_once_with()
        background_jobs.stop_all(stops)
        self.assertTrue(all(event.is_set() for event in events))

    def test_the_six_jobs(self):
        names = [start.__name__ for start in background_jobs.JOBS]
        self.assertEqual(
            names,
            [
                "start_low_stock_alerts",
                "start_looks_job",
                "start_order_reminders",
                "start_courier_emails",
                "start_order_areas",
                "start_photo_jobs",
            ],
        )

    def run_api(self, value):
        with (
            mock.patch.dict(os.environ, {"BACKGROUND_JOBS": value}),
            mock.patch.object(main, "open_pool"),
            mock.patch.object(main, "check_row_rules"),
            mock.patch.object(main, "close_pool"),
            mock.patch.object(main, "start_all", return_value=[]) as started,
            mock.patch.object(main, "stop_all") as stopped,
        ):
            os.environ.pop("RAILWAY_ENVIRONMENT_NAME", None)
            with TestClient(main.app):
                pass
        return started, stopped

    def test_the_api_starts_them_by_default(self):
        started, stopped = self.run_api("")
        started.assert_called_once_with()
        stopped.assert_called_once_with([])

    def test_the_api_leaves_them_to_the_worker(self):
        started, stopped = self.run_api("worker")
        started.assert_not_called()
        stopped.assert_called_once_with([])


class WorkerTests(unittest.TestCase):
    def test_the_code_revision_is_the_newest_migration(self):
        newest = sorted(path.stem for path in MIGRATIONS.glob("0*.py"))[-1]
        self.assertEqual(worker.code_revision(), newest)

    def test_it_waits_for_the_api_to_migrate(self):
        stop = threading.Event()
        found = iter([None, "0061_photos_in_r2", "0062_unused_photos"])
        with (
            mock.patch.object(worker, "code_revision", return_value="0062_unused_photos"),
            mock.patch.object(worker, "database_revision", side_effect=lambda: next(found)),
            mock.patch.object(worker, "CHECK_SECONDS", 0),
            mock.patch.object(worker.logger, "info"),
        ):
            self.assertTrue(worker.wait_for_migrations(stop))

    def test_stopped_while_waiting(self):
        stop = threading.Event()
        stop.set()
        with mock.patch.object(worker, "code_revision", return_value="x"):
            self.assertFalse(worker.wait_for_migrations(stop))

    def test_runs_the_jobs_until_stopped(self):
        stop = threading.Event()
        starts, events = jobs()
        with (
            mock.patch.object(worker, "open_pool") as opened,
            mock.patch.object(worker, "close_pool") as closed,
            mock.patch.object(worker, "wait_for_migrations", return_value=True),
            mock.patch.object(background_jobs, "JOBS", tuple(starts)),
            mock.patch.object(worker, "log_event") as logged,
        ):
            thread = threading.Thread(target=worker.run, args=(stop,))
            thread.start()
            for _ in range(200):
                if logged.called:
                    break
                stop.wait(0.01)
            self.assertTrue(all(start.called for start in starts))
            stop.set()
            thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertTrue(all(event.is_set() for event in events))
        opened.assert_called_once_with()
        closed.assert_called_once_with()

    def test_nothing_starts_when_stopped_before_the_migrations(self):
        stop = threading.Event()
        starts, _ = jobs()
        with (
            mock.patch.object(worker, "open_pool"),
            mock.patch.object(worker, "close_pool") as closed,
            mock.patch.object(worker, "wait_for_migrations", return_value=False),
            mock.patch.object(background_jobs, "JOBS", tuple(starts)),
        ):
            worker.run(stop)
        self.assertFalse(any(start.called for start in starts))
        closed.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
