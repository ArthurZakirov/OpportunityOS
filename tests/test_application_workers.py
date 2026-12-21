"""Use only synthetic controls and offline Chromium. Never call a model."""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from test_application_pool import dispatch, item
from run_workers import isolated_page, prepare, run


class WorkerTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "ledger.db"
        self.log = self.root / "application-log.jsonl"
        self.log.touch()
        self.ctx = {"jobs": str(self.root), "revision": "fixture"}
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        dispatch(self.db, dict(op="add", batch="demo", items=[item(i) for i in range(6)]), self.log)

    def test_refill_before_slow_worker_ends(self):
        started = threading.Event()
        refill = threading.Event()
        def handler(job):
            if job["id"] == 1:
                started.set()
                if not refill.wait(5):
                    return "stalled"
            elif job["id"] == 2:
                started.wait(5)
                raise TimeoutError
            else:
                refill.set()
            return "waiting for review"
        run(self.path, self.ctx, "demo", 10, 2, 4, handler)
        rows = dispatch(self.db, {"op": "status"})
        self.assertEqual([r["state"] for r in rows], ["blocked"] * 4 + ["not_started"] * 2)
        self.assertEqual(rows[0]["checkpoint"], "waiting for review")
        self.assertIn("failed", rows[1]["checkpoint"])

    def test_cli_protocol_without_model_calls(self):
        invoke = subprocess.run
        def stand_in(cmd, **kwargs):
            self.assertEqual(cmd[:2], ["codex", "exec"])
            self.assertIn("--ephemeral", cmd)
            self.assertEqual(cmd[cmd.index("--sandbox") + 1], "read-only")
            self.assertIn("Posting data", kwargs["input"])
            return invoke([sys.executable, "-c",
                           "import sys,pathlib;pathlib.Path(sys.argv[1]).write_text('fixture')",
                           cmd[cmd.index("-o") + 1]], **kwargs)
        def handle(job):
            directory = self.root / str(job["id"])
            directory.mkdir()
            return prepare(job, self.ctx, None, directory, 10)
        with patch("run_workers.subprocess.run", side_effect=stand_in):
            run(self.path, self.ctx, "demo", 3, 3, 6, handle)
        self.assertEqual(len(list(self.root.glob("*/review.txt"))), 6)

    @unittest.skipUnless(os.environ.get("TEST_CHROMIUM"), "set TEST_CHROMIUM for offline browser test")
    def test_same_origin_isolation(self):
        rendezvous = threading.Barrier(3, timeout=30)
        def handle(job):
            value = str(job["id"])
            with isolated_page(os.environ["TEST_CHROMIUM"]) as page:
                page.context.set_offline(True)
                page.route("**/*", lambda route: route.fulfill(
                    content_type="text/html", body="<form><input id='first'><textarea></textarea></form>"))
                page.goto("https://fixture.invalid/form")
                assert not page.evaluate("localStorage.length") and not page.context.cookies()
                page.fill("#first", value)
                page.fill("textarea", "draft " + value)
                page.evaluate("v => {localStorage.setItem('test',v);document.cookie='owner='+v}", value)
                rendezvous.wait()
                assert page.input_value("#first") == value
                assert page.input_value("textarea") == "draft " + value
                assert page.evaluate("localStorage.test") == value
                assert page.evaluate("document.cookie") == "owner=" + value
            return "isolation verified"
        run(self.path, self.ctx, "demo", 3, 3, 6, handle)
        rows = dispatch(self.db, {"op": "status"})
        self.assertEqual([r["checkpoint"] for r in rows], ["isolation verified"] * 6)


if __name__ == "__main__":
    unittest.main()
