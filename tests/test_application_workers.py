"""Use only synthetic controls and offline Chromium. Never call a model."""
import asyncio
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import AsyncMock, Mock, patch

from test_application_pool import dispatch, item
from run_workers import AccountHandoff, PreparationBrowser, prepare, run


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
        dispatch(self.db, dict(op="add", batch="demo", items=[item(i) for i in range(6, 24)]), self.log)

        async def exercise():
            async with PreparationBrowser.launch(os.environ["TEST_CHROMIUM"], 20) as service:
                async with service.exclusive_portal("Example.invalid"):
                    with self.assertRaises(ValueError):
                        async with service.exclusive_portal("example.invalid."):
                            self.fail("overlapping login")
                from playwright.async_api import Route
                probe = dict(id=777, claim="probe", url="https://fixture.invalid/jobs/777")
                response = Mock(status=200, headers={"content-type": "text/html"})
                response.body = AsyncMock(return_value=b"<p>fixture text</p><script>location='/wrong'</script>")
                with patch.object(Route, "fetch", new=AsyncMock(return_value=response)) as fetch:
                    self.assertEqual(await service.inspect(probe), "fixture text")
                    fetch.assert_awaited_once_with(max_redirects=0, timeout=25000)
                    response.body.return_value = b"<input type=password>"
                    for _ in range(2):
                        with self.assertRaises(AccountHandoff):
                            await service.inspect(probe)
                    self.assertEqual(fetch.await_count, 2)
                self.assertFalse(service.browser.contexts)
                ready = asyncio.Event()
                pinned = {}

                async def form(job):
                    async with service.pinned(job) as page:
                        await page.context.set_offline(True)
                        await page.route("**/*", lambda route: route.fulfill(
                            content_type="text/html", body="<form><input id='first'><textarea></textarea></form>"))
                        await page.goto(job["url"])
                        service.verify(job, page)
                        assert not await page.evaluate("localStorage.length") and not await page.context.cookies()
                        value = str(job["id"])
                        await page.fill("#first", value)
                        await page.fill("textarea", "draft " + value)
                        await page.evaluate("v => {localStorage.setItem('test',v);document.cookie='owner='+v}", value)
                        if not ready.is_set():
                            pinned[value] = page
                            if len(pinned) == 20:
                                self.assertEqual(len(service.browser.contexts), 20)
                                ready.set()
                            await asyncio.wait_for(ready.wait(), 40)
                            other = next(p for p in pinned.values() if p != page)
                            with self.assertRaises(ValueError):
                                service.verify(job, other)
                        with self.assertRaises(ValueError):
                            service.verify(dict(job, claim="stale"), page)
                        service.verify(job, page)
                        assert await page.input_value("#first") == value
                        assert await page.input_value("textarea") == "draft " + value
                        assert await page.evaluate("localStorage.test") == value
                        assert await page.evaluate("document.cookie") == "owner=" + value
                        return "isolation verified"

                def handle(job):
                    return asyncio.run_coroutine_threadsafe(form(job), service.loop).result(timeout=60)

                await asyncio.to_thread(run, self.path, self.ctx, "demo", 20, 20, 24, handle)
                self.assertEqual(len(pinned), 20)
                self.assertFalse(service.pages)
                self.assertFalse(service.browser.contexts)
                with self.assertRaises(ValueError):
                    await service.inspect(dict(id=99, claim="fake", url="https://de.linkedin.com/jobs/view/1"))
                self.assertFalse(service.browser.contexts)

        asyncio.run(exercise())
        rows = dispatch(self.db, {"op": "status"})
        self.assertEqual([r["checkpoint"] for r in rows], ["isolation verified"] * 24)


if __name__ == "__main__":
    unittest.main()
