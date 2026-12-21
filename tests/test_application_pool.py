"""Offline fixtures. Each test uses a new local database and synthetic log."""
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/job-application-operator/scripts"))
from application_pool import dispatch, posting


def item(i):
    return {"url": f"https://demo.jobs.personio.com/job/{i}/apply",
            "sources": [f"https://www.linkedin.com/jobs/view/example-{i}/"]}


class PoolTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "pool.db"
        self.log = Path(tmp.name) / "log.jsonl"
        self.log.touch()
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        self.call("add", items=[item(i) for i in range(1, 7)])

    def call(self, op, **args):
        return dispatch(self.db, dict(batch="demo", op=op, **args), self.log)

    def test_manual_handoff_never_claims_an_alternate_route(self):
        manual = self.call("add", easy_apply_only=True, **item(1))[0]
        self.assertEqual(manual["state"], "blocked")
        self.assertEqual(self.call("add", url=item(1)["url"])[0]["state"], "blocked")
        with self.assertRaises(ValueError):
            self.call("resume", id=1, resolved=True)
        self.assertEqual(self.call("claim", capacity=1)[0]["id"], 2)
        self.call("reconcile", id=1, result="receipt", evidence="verified receipt", stopped=True)
        self.assertEqual(self.call("status")[0]["state"], "submitted")

    def test_direct_route_and_manual_source(self):
        row = self.call("add", url="https://de.linkedin.com/jobs/view/900")[0]
        self.assertEqual(row["state"], "blocked")
        with self.assertRaises(ValueError):
            self.call("route", id=row["id"], verified_unattempted=True, url=item(1)["url"])
        self.call("route", id=row["id"], verified_unattempted=True, url=item(9)["url"])
        self.call("resume", id=row["id"], resolved=True)
        jobs = self.call("claim", capacity=8, slots=8)
        self.assertEqual(len(jobs), 7)
        self.assertTrue(all("personio." in job["url"] for job in jobs))
        owner = dict(id=1, claim=jobs[0]["claim"], tab="browser:1")
        self.call("tab", **owner)
        with self.assertRaises(ValueError):
            self.call("check", **owner, url=item(1)["sources"][0])
        with self.assertRaises(ValueError):
            self.call("add", url="https://lnkd.in/short")

    def test_import_and_preserve_open_jobs(self):
        self.log.write_text(json.dumps({"submitted": True, "applicationUrl": item(1)["url"]}))
        self.call("import_log")
        self.call("import_log")
        self.call("add", items=[dict(item(7), initial="blocked", checkpoint="review"),
                                dict(item(8), initial="skipped", checkpoint="outside scope")])
        rows = self.call("status")
        self.assertEqual(len(rows), 8)
        self.assertEqual(rows[0]["state"], "submitted")
        self.assertTrue(rows[0]["evidence"])
        self.assertEqual([r["state"] for r in rows[-2:]], ["blocked", "skipped"])

    def test_verified_absence_needs_a_new_decision(self):
        job = self.call("claim", capacity=1)[0]
        ids = dict(id=1, claim=job["claim"], tab="tab-1")
        self.call("tab", **ids)
        dispatch(self.db, dict(op="begin", **ids, url=job["url"], authorized=True), self.log, True)
        self.call("submission_unknown", id=1, claim=job["claim"])
        self.call("reconcile", id=1, result="verified_absent", evidence="employer check", stopped=True)
        self.assertEqual(self.call("status")[0]["state"], "blocked")
        self.call("reattach", id=1, previous="tab-1", tab="tab-2", verified=True)
        self.call("resume", id=1, resolved=True)
        self.assertEqual(self.call("claim", capacity=1)[0]["tab"], "tab-2")

    def test_race(self):
        def claim(_):
            db = sqlite3.connect(self.path, timeout=10)
            try:
                return dispatch(db, dict(op="claim", batch="demo", capacity=4), self.log)
            finally:
                db.close()
        with ThreadPoolExecutor(12) as pool:
            jobs = [r for result in pool.map(claim, range(12)) for r in result]
        self.assertEqual(len(jobs), 4)
        self.assertEqual(len({j["id"] for j in jobs}), 4)

    def test_identity(self):
        self.assertEqual(posting("https://jobs.ashbyhq.com/demo/abc/application"),
                         posting("https://jobs.ashbyhq.com/demo/abc"))
        self.assertEqual(posting("https://example.org/apply?pid=12&utm_source=x"),
                         posting("https://example.org/view?pid=12"))
        self.assertEqual(self.call("add", url="https://demo.jobs.personio.de/job/1")[0]["id"], 1)
        self.assertEqual(self.call("add", url="https://linkedin.com/jobs/view/1")[0]["id"], 1)
        with self.assertRaises(ValueError):
            self.call("add", url=item(1)["url"], sources=item(2)["sources"])
        with self.assertRaises(ValueError):
            self.call("add", url="https://example.org/job/9?token=private")
        self.log.write_text(json.dumps({"submitted": True, "applicationUrl": item(1)["url"]}))
        self.assertEqual(self.call("claim", capacity=1)[0]["id"], 2)

    def test_park_and_refill(self):
        jobs = self.call("claim", capacity=3, target=100, slots=100)
        self.assertEqual(len(jobs), 3)
        first = dict(id=1, claim=jobs[0]["claim"])
        self.call("tab", **first, tab="browser:1")
        with self.assertRaises(sqlite3.IntegrityError):
            self.call("tab", id=2, claim=jobs[1]["claim"], tab="browser:1")
        self.call("block", **first, checkpoint="missing input")
        self.assertEqual(self.call("claim", capacity=3)[0]["id"], 4)
        self.call("resume", id=1, resolved=True)
        self.call("recover", id=2, stopped=True)
        again = self.call("claim", capacity=3)[0]
        self.assertEqual((again["tab"], again["checkpoint"]), ("browser:1", "missing input"))
        self.assertNotEqual(first["claim"], again["claim"])
        with self.assertRaises(ValueError):
            self.call("skip", **first)
        self.assertEqual(self.call("status")[2]["state"], "in_progress")

    def test_submission_unknown(self):
        job = self.call("claim", capacity=1)[0]
        ids = dict(id=job["id"], claim=job["claim"], tab="browser:1")
        self.call("tab", **ids)
        req = dict(op="begin", **ids, url=job["url"], authorized=True)
        with self.assertRaises(ValueError):
            dispatch(self.db, req, self.log)
        with self.assertRaises(ValueError):
            dispatch(self.db, dict(req, authorized=False), self.log, True)
        dispatch(self.db, req, self.log, True)
        with self.assertRaises(ValueError):
            dispatch(self.db, req, self.log, True)
        self.db.close()
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        self.call("recover", id=1, stopped=True)
        with self.assertRaises(ValueError):
            self.call("resume", id=1, resolved=True)
        self.assertEqual(self.call("claim", capacity=1)[0]["id"], 2)
        self.call("reconcile", id=1, result="receipt", evidence="receipt seen", stopped=True)
        self.assertEqual(self.call("add", **item(1))[0]["state"], "submitted")

    def test_receipt_between_claim_and_click(self):
        job = self.call("claim", capacity=3, target=1)[0]
        self.assertFalse(self.call("claim", capacity=3, target=1))
        self.call("tab", id=1, claim=job["claim"], tab="t")
        self.log.write_text(json.dumps({"submitted": True, "applicationUrl": item(1)["sources"][0]}))
        with self.assertRaises(ValueError):
            dispatch(self.db, dict(op="begin", id=1, claim=job["claim"], tab="t",
                                   url=job["url"], authorized=True), self.log, True)


if __name__ == "__main__":
    unittest.main()
