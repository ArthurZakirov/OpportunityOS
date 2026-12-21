"""No external browser or personal data."""

import datetime
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/job-application-operator/scripts"))
from application_pool import dispatch
from mappings import approved, numeric, BASE, option
from owner_run import Trail, status, validate
from owner_benchmark import job, snapshot
from safety import PATTERN


class ScopeTests(unittest.TestCase):
    def test_denials(self):
        item = job(1, 13)
        scope = dict(version=1, jobs=[item], action="submit", expires=time.time() + 300)
        self.assertEqual(len(validate(scope)), 1)
        for changes in (
            dict(expires=0),
            dict(action="preview"),
            dict(jobs=[item, dict(item, url=item["url"] + "/apply")]),
            dict(jobs=[dict(item, url="https://www.linkedin.com/jobs/view/123")]),
            dict(jobs=[dict(item, portal_permitted=False)]),
        ):
            with self.assertRaises(ValueError):
                validate({**scope, **changes})

    def test_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "history"
            items = [dict(url=f"https://example.invalid/job/{i}") for i in (7, 11, 12, 14, 16)]
            log.write_text(
                "".join(
                    json.dumps(
                        dict(
                            applicationUrl=item["url"],
                            submitted=i in (1, 2),
                            status="submitted" if i in (1, 2) else "submission_unknown",
                        )
                    )
                    + "\n"
                    for i, item in enumerate(items)
                )
            )
            with sqlite3.connect(":memory:") as db:
                rows = dispatch(db, dict(op="add", batch="scope", items=items), log)
                self.assertEqual([x["state"] for x in rows].count("submitted"), 2)
                self.assertEqual(dispatch(db, dict(op="claim", batch="scope", capacity=20), log), [])

    def test_mappings(self):
        shared, profile, policy = snapshot()
        date = datetime.date(2026, 12, 1)
        answers, _ = approved(shared, profile, policy, date, "en", "DE")
        self.assertEqual(answers["legal.visaSponsorshipNeeded.DE"], "No")
        self.assertNotIn(
            "legal.visaSponsorshipNeeded.DE", approved(shared, profile, policy, date, "en", "GB")[0]
        )
        with self.assertRaises(ValueError):
            option("languages.english", answers["languages.english"], ["C1", "C2", "Native"])
        with self.assertRaises(ValueError):
            numeric(BASE, answers[BASE], "Total compensation")
        self.assertTrue(PATTERN.search("CAPTCHA verification failed"))

    def test_only_receipts_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            trail = Trail(Path(tmp) / "trail")
            for i, stage in enumerate(["receipt", "unknown", "blocked"]):
                trail.emit(i, "assigned")
                trail.emit(i, stage)
                trail.emit(i, "released")
            self.assertEqual(status(trail.path)["receipts"], 1)


class ReconciliationTests(unittest.IsolatedAsyncioTestCase):
    async def test_late_receipt_observation_only(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, patch
        from owner_run import reconcile_visible

        body = SimpleNamespace(inner_text=AsyncMock(return_value="Still processing"))
        page = SimpleNamespace(url="https://example.invalid/job/1", locator=lambda _: body)
        events = []
        owner = SimpleNamespace(
            page=page,
            bound_page=page,
            context=SimpleNamespace(pages=[page]),
            url=page.url,
            closed=True,
            attempted=True,
            reason="unverified",
            original="apply",
            receipts=["Application submitted successfully"],
            job={"id": 1},
            db=None,
            log=None,
            fresh=lambda: True,
            event=events.append,
        )
        with patch("owner_run.challenged", return_value=False), patch("owner_run.dispatch") as call:
            await reconcile_visible(owner)
            call.assert_not_called()
            body.inner_text.return_value = owner.receipts[0]
            await reconcile_visible(owner)
            call.assert_called_once()
            self.assertEqual(call.call_args.args[1]["op"], "reconcile")
            self.assertEqual(events, ["receipt"])

    async def test_refill_and_host_hold(self):
        from owner_run import pool
        from types import SimpleNamespace
        import asyncio

        released = []

        class Context:
            async def close(self):
                pass

            async def route(self, *args):
                pass

            async def new_page(self):
                return SimpleNamespace(context=self, set_default_timeout=lambda _: None)

        class Browser:
            async def new_context(self, **kwargs):
                return Context()

        async def driver(owner):
            if owner.rank == 1:
                await asyncio.sleep(0.05)
            owner.park("captcha" if owner.rank in (2, 3) else "missing_answer")
            released.append(owner.rank)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            jobs = [
                dict(job(1, 13), url=f"https://{'held' if i in (2, 3, 4) else 'other'}.invalid/job/{i}")
                for i in range(1, 6)
            ]
            log = root / "history"
            log.touch()
            with sqlite3.connect(":memory:") as db:
                await pool(
                    Browser(),
                    db,
                    log,
                    {"jobs": jobs},
                    snapshot(),
                    [{}] * 5,
                    {},
                    lambda: True,
                    None,
                    Trail(root / "trail"),
                    root / "pause",
                    2,
                    driver,
                )
            self.assertEqual(released, [2, 3, 5, 1])
            self.assertEqual(status(root / "trail")["jobs"][3]["reason"], "paused")

    def test_expiry_revocation_pause_and_snapshot(self):
        from owner_run import still_valid

        with tempfile.TemporaryDirectory() as tmp:
            pause, scope, grant, source = [Path(tmp) / s for s in ("pause", "scope", "grant", "source")]
            for p in (scope, grant, source):
                p.write_bytes(b"approved")

            def valid(ttl=60):
                return still_valid(
                    pause, scope, b"approved", grant, b"approved", time.time() + ttl, {source: b"approved"}
                )

            self.assertTrue(valid())
            self.assertFalse(valid(-1))
            pause.touch()
            self.assertFalse(valid())
            pause.unlink()
            for p in (scope, grant, source):
                p.write_bytes(b"changed")
                self.assertFalse(valid())
                p.unlink()
                self.assertFalse(valid())
                p.write_bytes(b"approved")


class RecentRoleTests(unittest.TestCase):
    def test_require_unique_role_and_shared_match(self):
        from mappings import resolve
        from profile_owner import FILES

        shared = {"employment": {"jobTitle": "Engineer", "employer": {"name": "Sample"}}}
        employer = {
            "name": "Sample Ltd",
            "aliases": ["Sample"],
            "roles": [
                {"title": "Engineer", "status": "current", "relationship": "employee", "sources": ["cv"]}
            ],
        }
        profile = {"employerHistory": {"employers": [employer]}}

        def title():
            return resolve("employment.jobTitle", "employment.jobTitle", shared, profile, None, "en")

        self.assertEqual(title(), "Engineer")
        self.assertEqual(FILES["resume/cv"], "resume")
        shared["employment"]["jobTitle"] = "Different"
        with self.assertRaises(ValueError):
            title()
        shared["employment"]["jobTitle"] = "Engineer"
        profile["employerHistory"]["employers"].append(employer)
        with self.assertRaises(ValueError):
            title()
