# /// script
# requires-python = ">=3.10"
# dependencies = ["PyYAML>=6,<7"]
# ///
"""Private local dispatch ledger. No browser, form, credential or submission API."""
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import sys
from urllib.parse import parse_qsl, urlencode, urlsplit

sys.dont_write_bytecode = True


def manual_host(url):
    host = (urlsplit(url).hostname or "").rstrip(".")
    return any(host == domain or host.endswith("." + domain)
               for domain in ("linkedin.com", "lnkd.in"))


def posting(url):
    """Retain identity parameters only, never session or tracking parameters."""
    u = urlsplit(url)
    host = (u.hostname or "").removeprefix("www.")
    if u.scheme != "https" or not host or u.username or u.password:
        raise ValueError("use a public HTTPS posting URL")
    path = u.path.rstrip("/")
    ids = {k.lower(): v for k, v in parse_qsl(u.query)
           if k.lower() in {"pid", "jobid", "job_id", "gh_jid", "currentjobid", "id"}}
    if manual_host(url):
        match = re.search(r"/jobs/view/(?:[^/]*-)?(\d+)$", path)
        number = match[1] if match else ids.get("currentjobid", "")
        if not number.isdigit():
            raise ValueError("resolve the source posting")
        return "https://linkedin.com/jobs/view/" + number
    match = re.fullmatch(r"([^.]+)\.jobs\.personio\.(?:de|com)", host)
    if match and re.fullmatch(r"/job/\d+(?:/apply)?", path):
        return f"https://{match[1]}.jobs.personio.de/job/{path.split('/')[2]}"
    if host == "jobs.ashbyhq.com":
        path = path.removesuffix("/application")
    if "pid" in ids:
        path, ids = "", {"pid": ids["pid"]}
    if not ids and (not path or path.lower() in {"/apply", "/jobs", "/careers", "/application"}):
        raise ValueError("resolve a stable job-specific posting")
    return "https://" + host + path + ("?" + urlencode(sorted(ids.items())) if ids else "")


SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs(
 id INTEGER PRIMARY KEY, batch TEXT NOT NULL, url TEXT UNIQUE NOT NULL,
 state TEXT NOT NULL DEFAULT 'not_started', claim TEXT UNIQUE, tab TEXT UNIQUE,
 checkpoint TEXT, evidence TEXT, manual INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS aliases(url TEXT PRIMARY KEY, job INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS by_job ON aliases(job);
CREATE INDEX IF NOT EXISTS pending ON jobs(batch,state,id);
"""


def submitted_keys(log):
    keys = {}
    for number, line in enumerate(log.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        row = json.loads(line)
        if not isinstance(row["submitted"], bool):
            raise ValueError("invalid application log")
        if row["submitted"] or row.get("status") in {"submitted", "submission_unknown", "uncertain", "submitting"}:
            if not row.get("applicationUrl"):
                raise ValueError("resolve missing logged posting identity")
            for field in ("applicationUrl", "sourceUrl"):
                if row.get(field):
                    key = posting(row[field])
                    if row["submitted"] or key not in keys:
                        keys[key] = ("submitted" if row["submitted"] else "submission_unknown",
                                     f"application-log.jsonl line {number}")
    return keys


def sync_receipt(db, job, logged):
    matches = [logged[key] for key in aliases(db, job) if key in logged]
    if not matches:
        return False
    state, evidence = min(matches, key=lambda match: match[0] != "submitted")
    db.execute("""UPDATE jobs SET state=?,evidence=?,claim=NULL,tab=NULL
                  WHERE id=? AND state!='submitted'""", (state, evidence, job))
    return True


def safe_url(url):
    u = urlsplit(url)
    if u.fragment or any(k.lower() not in {"pid", "jobid", "job_id", "gh_jid",
                                          "currentjobid", "id", "hl", "sort_by", "hrm_action"}
                         and not k.lower().startswith("utm_") for k, _ in parse_qsl(u.query)):
        raise ValueError("use a clean public posting without session data")
    return url


def add(db, req, logged):
    urls = [req["url"], *req.get("sources", [])]
    if not req["batch"] or any(not v for v in urls):
        raise ValueError("batch and public posting required")
    keys = {posting(url) for url in urls}
    prior = {row[0] for key in keys for row in
             db.execute("SELECT job FROM aliases WHERE url=?", (key,))}
    if len(prior) > 1:
        raise ValueError("conflicting identities: reconcile before dispatch")
    manual = req.get("easy_apply_only") is True or manual_host(req["url"])
    if prior:
        job = prior.pop()
    else:
        job = db.execute("INSERT INTO jobs(batch,url) VALUES(?,?)",
                         (req["batch"], safe_url(req["url"]))).lastrowid
        initial = req.get("initial", "not_started")
        if initial not in {"not_started", "blocked", "skipped"} or (
                initial != "not_started" and not req.get("checkpoint")):
            raise ValueError("invalid initial state or missing reason")
        db.execute("UPDATE jobs SET state=?, checkpoint=? WHERE id=?",
                   (initial, req.get("checkpoint"), job))
    db.executemany("INSERT OR IGNORE INTO aliases VALUES(?,?)",
                   [(key, job) for key in keys])
    if not sync_receipt(db, job, logged) and manual:
        db.execute("""UPDATE jobs SET state='blocked',claim=NULL,
                      checkpoint='Manual handoff only',manual=1 WHERE id=?
                      AND state IN ('not_started','in_progress','blocked')""", (job,))
    return dict(db.execute("SELECT id,state,batch FROM jobs WHERE id=?", (job,)).fetchone())


def dispatch(db, req, log=None, autonomous=False):
    """One short transaction per command. Nothing waits on a worker under lock."""
    op = req["op"]
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    with db:
        db.execute("BEGIN IMMEDIATE")
        if op in {"route", "add", "claim", "check", "begin"}:
            logged = submitted_keys(log)
        if op == "import_log":
            logged = submitted_keys(log)
            for number, line in enumerate(log.read_text(encoding="utf-8").splitlines(), 1):
                if not line.strip():
                    continue
                record = json.loads(line)
                if record["submitted"]:
                    url = record["applicationUrl"]
                    sources = [record["sourceUrl"]] if record.get("sourceUrl") else []
                    add(db, dict(url=url, sources=sources, batch="history"), logged)
            return "imported"
        if op == "add":
            items = req.get("items", [req])
            return [add(db, {**item, "batch": req["batch"]}, logged) for item in items]
        if op == "status":
            return [dict(row) for row in db.execute(
                "SELECT id,batch,url,state,tab,checkpoint,evidence FROM jobs "
                "WHERE (? IS NULL OR batch=?) ORDER BY id", (req.get("batch"), req.get("batch")))]
        if op == "claim":
            active = db.execute("SELECT count(*) FROM jobs WHERE state IN ('in_progress','submitting')").fetchone()[0]
            capacity = int(req["capacity"])
            target = int(req.get("target", capacity))
            count = min(min(target, capacity) - active, int(req.get("slots", 1)))
            result = []
            for row in db.execute("SELECT * FROM jobs WHERE batch=? AND state='not_started' ORDER BY id",
                                  (req["batch"],)):
                if count <= 0:
                    break
                job = row["id"]
                if sync_receipt(db, job, logged):
                    continue
                token = secrets.token_hex(16)
                db.execute("UPDATE jobs SET state='in_progress',claim=? WHERE id=?", (token, job))
                result.append({**dict(row), "state": "in_progress", "claim": token})
                count -= 1
            return result

        job = req["id"]
        row = db.execute("SELECT * FROM jobs WHERE id=?", (job,)).fetchone()
        if not row:
            raise ValueError("unknown job")
        state = row["state"]
        if op == "route" and state == "blocked" and row["manual"] and req.get("verified_unattempted") is True:
            url = safe_url(req["url"])
            if manual_host(url) or row["tab"]:
                raise ValueError("verify external posting and existing draft")
            key = posting(url)
            if aliases(db, job).union({key}).intersection(logged):
                raise ValueError("existing application")
            db.execute("INSERT OR IGNORE INTO aliases VALUES(?,?)", (key, job))
            if key not in aliases(db, job):
                raise ValueError("posting belongs to another job")
            db.execute("UPDATE jobs SET manual=0,url=?,checkpoint='Review direct route' WHERE id=?",
                       (url, job))
            return "blocked"
        if op == "recover" and state in {"in_progress", "submitting"} and req.get("stopped") is True:
            state = "submission_unknown" if state == "submitting" else "blocked"
            req.setdefault("checkpoint", row["checkpoint"] or "Interrupted: verify draft and receipt")
        elif op == "resume" and state == "blocked" and not row["manual"] and req.get("resolved") is True:
            state = "not_started"
        elif op == "reattach" and state == "blocked" and req.get("verified") is True:
            if not req.get("tab") or req.get("previous") != row["tab"]:
                raise ValueError("verify both old and restored draft tabs")
            db.execute("UPDATE jobs SET tab=? WHERE id=?", (req["tab"], job))
            return "blocked"
        elif op == "reconcile" and state in {"submission_unknown", "submitting", "blocked"} and req.get("stopped") is True:
            if state == "blocked" and req.get("result") != "receipt":
                raise ValueError("only a verified manual receipt can close a parked draft")
            if not req.get("evidence"):
                raise ValueError("independent evidence required")
            state = {"receipt": "submitted", "verified_absent": "blocked"}[req["result"]]
            if state == "blocked":
                req.setdefault("checkpoint", "Verified absent: decision required before resume")
        elif state in {"in_progress", "submitting"} and row["claim"] and req.get("claim") == row["claim"]:
            if op == "tab" and state == "in_progress" and req.get("tab"):
                if row["tab"] and row["tab"] != req["tab"]:
                    raise ValueError("preserve the existing draft tab")
                db.execute("UPDATE jobs SET tab=? WHERE id=?", (req["tab"], job))
                return "attached"
            if op in {"check", "begin"} and state == "in_progress":
                keys = aliases(db, job)
                if (manual_host(req["url"]) or posting(req["url"]) != posting(row["url"])
                        or keys.intersection(logged) or not row["tab"] or req["tab"] != row["tab"]):
                    raise ValueError("stop: check posting, receipt and tab ownership")
                if op == "check":
                    return "owned"
                if not autonomous or req.get("authorized") is not True:
                    raise ValueError("submission policy or explicit authorization missing")
                db.execute("UPDATE jobs SET state='submitting' WHERE id=?", (job,))
                return "submitting"
            if op == "block" and state == "in_progress" and req.get("checkpoint"):
                state = "blocked"
            elif op == "skip" and state == "in_progress":
                state = "skipped"
            elif op == "submission_unknown" and state == "submitting":
                state = "submission_unknown"
            elif op == "receipt" and state == "submitting" and req.get("evidence"):
                state = "submitted"
            else:
                raise ValueError("invalid transition")
        else:
            raise ValueError("stop: stale claim or invalid transition")
        if state in {"submitted", "skipped"}:
            db.execute("UPDATE jobs SET tab=NULL WHERE id=?", (job,))
        db.execute("""UPDATE jobs SET state=?,claim=NULL,
                   checkpoint=coalesce(?,checkpoint),evidence=coalesce(?,evidence) WHERE id=?""",
                   (state, req.get("checkpoint"), req.get("evidence"), job))
        return state


def aliases(db, job):
    return {row[0] for row in db.execute("SELECT url FROM aliases WHERE job=?", (job,))}


def ledger_path():
    directory = Path.home() / ".local/state/OpportunityOS"
    os.umask(0o077)
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    return directory / "applications.sqlite3"


def display(rows):
    print("ID | Batch | State | URL | Blocker or evidence | Suggested Applied")
    for row in rows:
        detail = row["evidence"] if row["state"] == "submitted" else row["checkpoint"]
        print(" | ".join(str(x or "-") for x in
                         (row["id"], row["batch"], row["state"], row["url"], detail, "Yes" if row["state"] == "submitted" and detail else "-")))


def main():
    import yaml
    from check_context import check

    req = json.load(sys.stdin)
    log = None
    autonomous = False
    if req["op"] in {"route", "add", "claim", "check", "begin", "import_log"}:
        repo = os.environ.get("SELF_SOURCE_REPO", "~/Repos/self-source")
        if not repo.strip():
            raise ValueError("missing private source")
        jobs = Path(check(Path(repo).expanduser().resolve())["jobs"])
        log = jobs / "application-log.jsonl"
        policy = yaml.safe_load((jobs / "field-answer-policy.yaml").read_bytes())["submission"]
        autonomous = (policy["autoSubmitAllowed"] is True and
                      policy["defaultMode"] == "auto_submit_when_fully_answerable")
    db = sqlite3.connect(ledger_path(), timeout=30)
    try:
        result = dispatch(db, req, log, autonomous)
        if req["op"] == "status" and req.get("format") == "table":
            display(result)
        else:
            print(json.dumps(result))
    finally:
        db.close()


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError, sqlite3.Error) as error:
        raise SystemExit(f"Queue stopped ({type(error).__name__}). Check status before retrying.") from None
