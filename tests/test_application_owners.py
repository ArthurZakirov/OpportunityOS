"""Offline server and real browser. Enable the separate model proof only with authorization."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/job-application-operator/scripts"))
from application_pool import dispatch
from application_owners import Owner, run_owners


class Fixture:
    def __init__(self, path, browser):
        self.root, self.browser = path, browser
        self.db = sqlite3.connect(path / "ledger")
        self.log = path / "log"
        self.log.touch()
        self.posts = []

    async def owner(self, n):
        url = f"https://fixture.invalid/jobs/{n}"
        key = f"synthetic-{n}"
        doc = self.root / (str(n) + ".txt")
        doc.write_text(key)
        ctx = await self.browser.new_context(service_workers="block")
        await ctx.set_offline(True)

        async def route(r):
            if r.request.url != url:
                return await r.abort()
            if r.request.method == "POST":
                body = r.request.post_data_buffer
                valid = (b'name="person"\r\n\r\n' + key.encode() + b'\r\n' in body
                         and b'name="proof"\r\n\r\n' + key.encode() + b'\r\n' in body
                         and doc.name.encode() in body and n not in self.posts)
                if valid:
                    self.posts.append(n)
                return await r.fulfill(content_type="text/html", body="Receipt " + key if valid else "Invalid")
            await r.fulfill(content_type="text/html", body=f"""
                <title>Fixture {n}</title><form method=post enctype="multipart/form-data">
                <label>Name<input name=person required></label>
                <label>Document<input name=document type=file required></label>
                <input name=proof type=hidden><button>Submit</button></form>
                <script>const file=document.querySelector('[type=file]');
                file.onchange=async()=>document.querySelector('[name=proof]').value=await file.files[0].text();
                </script>""")

        await ctx.route("**/*", route)
        page = await ctx.new_page()
        dispatch(self.db, dict(op="add", url=url, batch="fixture"), self.log)
        claim, = dispatch(self.db, dict(op="claim", batch="fixture", capacity=100), self.log)
        tab = f"fixture-{n}"
        dispatch(self.db, dict(op="tab", id=claim["id"], tab=tab, claim=claim["claim"]))
        return Owner(self.db, self.log, claim, page, tab, url, [
            ("text", "input[name=person]", ["name"], True),
            ("file", "input[name=document]", ["cv"], True),
            ("submit", "button", [], True)], ["Receipt " + key], self.root / "pause",
            authorized_urls={(url, url)}, answers={"name": key},
            documents={"cv": (doc, hashlib.sha256(doc.read_bytes()).hexdigest())},
            briefing="Local synthetic form only. Fully authorized and eligible. Complete all actions now.",
            fresh=lambda: True, rank=n)


@unittest.skipUnless(os.environ.get("TEST_CHROMIUM"), "offline Chromium required")
class OwnerTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from playwright.async_api import async_playwright
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        pw = await async_playwright().start()
        self.addAsyncCleanup(pw.stop)
        browser = await pw.chromium.launch(executable_path=os.environ["TEST_CHROMIUM"])
        self.addAsyncCleanup(browser.close)
        self.fixture = Fixture(Path(tmp.name), browser)
        self.addCleanup(self.fixture.db.close)

    async def test_guards(self):
        o = await self.fixture.owner(1)
        act = o.handle
        token = o.job["claim"]
        o.job["claim"] = "invalid"
        with self.assertRaises(ValueError):
            await act(dict(action="open"))
        o.job["claim"] = token
        await act(dict(action="open"))
        with self.assertRaises(ValueError):
            await run_owners([o, o])
        other = await o.context.new_page()
        with self.assertRaises(ValueError):
            await act(dict(action="inspect"))
        await other.close()
        o.pause.touch()
        with self.assertRaises(ValueError):
            await act(dict(action="fill", fields={"0": "name"}))
        o.pause.unlink()
        await act(dict(action="fill", fields={"0": "name"}))
        await act(dict(action="upload", control=1, document="cv"))
        await act(dict(action="validate"))
        await act(dict(action="submit", control=2))
        with self.assertRaises(ValueError):
            await act(dict(action="submit", control=2))
        o.park("unverified")
        self.assertEqual(self.fixture.posts, [1])
        self.assertEqual(dispatch(self.fixture.db, dict(op="status"))[0]["state"], "submission_unknown")
        self.assertEqual(dispatch(self.fixture.db, dict(op="claim", batch="fixture", capacity=1), self.fixture.log), [])

    @unittest.skipUnless(os.environ.get("AUTHORIZED_AGENT_PROOF"), "requires explicit model authorization")
    async def test_codex_owners(self):
        count = int(os.environ.get("AGENT_COUNT", "20"))
        owners = [await self.fixture.owner(i) for i in range(1, count+1)]
        reports = await run_owners(owners, slots=count)
        Path(os.environ["AUTHORIZED_AGENT_PROOF"]).write_text(json.dumps(reports, indent=2))
        self.assertEqual(sorted(self.fixture.posts), list(range(1, count+1)))
        self.assertTrue(all(r["state"] == "submitted" for r in dispatch(self.fixture.db, dict(op="status"))))
        self.assertTrue(all(r["returncode"] == 0 for r in reports))
