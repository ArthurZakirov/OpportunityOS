# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright>=1.48", "pyyaml>=6"]
# ///
"""Default to preview. A live run additionally requires the exact externally approved digest."""

import argparse
import asyncio
from collections import Counter
import hashlib
import math
import json
import os
from pathlib import Path
import secrets
import sqlite3
import subprocess
import sys
import time
from urllib.parse import urlsplit

import yaml
from application_owners import require, run_one
from application_pool import dispatch, ledger_path, manual_host, posting, safe_url, submitted_keys
from check_context import check
from profile_owner import ProfileOwner
from safety import challenged

PHRASES = [
    "Thank you for your application",
    "Thank you for applying",
    "Application submitted successfully",
    "Vielen Dank für Ihre Bewerbung",
    "Vielen Dank für deine Bewerbung",
    "Your application has been submitted",
    "We have received your application",
    "We are really looking forward to screening your application documents",
]
NEXT = {
    "captcha": "manual challenge",
    "login": "manual sign-in",
    "unsupported": "review field mapping",
    "eligibility": "review listing criteria",
    "missing_answer": "confirm required answer",
    "unknown": "verify receipt only",
    "receipt": "no further action",
    "locked": "do not retry",
    "paused": "review grant or host hold",
    "ambiguous_country": "confirm address or phone country",
    "unmapped_required": "review required field",
    "unsupported_widget": "review widget",
    "technical": "inspect retained draft",
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def validate(scope):
    require(type(scope["expires"]) in (int, float) and math.isfinite(scope["expires"]))
    require(scope["version"] == 1 and scope["action"] == "submit" and scope["expires"] > time.time())
    require(isinstance(scope["jobs"], list) and scope["jobs"])
    seen = set()
    for item in scope["jobs"]:
        url = safe_url(item["url"])
        host = urlsplit(url).hostname
        require(not manual_host(url) and host and not set(host.split(".")) & {"linkedin", "licdn", "lnkd"})
        require(not urlsplit(url).username and not urlsplit(url).password)
        require(posting(url) not in seen and item["title"].strip() and item["listing"].strip())
        require(item["country"] in {"DE", "GB"} and item["lang"] in {"de", "en"})
        require(item["authorized"] is True and item["portal_permitted"] is True)
        seen.add(posting(url))
    return seen


def documents(item, manifest):
    result = {}
    for key, doc in item.get("documents", {}).items():
        require(key in {"letter", "resume", "references", "degree", "transcript"})
        path = Path(doc["path"])
        require(path.is_absolute() and path.suffix.lower() == ".pdf" and path.is_file())
        digest = sha(path.read_bytes())
        require(digest == doc["sha256"])
        if key == "letter":
            require(doc["approved_for"] == item["url"])
        else:
            remote = manifest[key]["remoteSource"]
            require(doc["fileId"] == remote["fileId"] and digest == remote.get("sha256", digest))
        result[key] = (path, digest)
    return result


class Trail:
    def __init__(self, path):
        self.path = path
        self.start = time.monotonic()
        self.active = self.peak = 0

    def emit(self, rank, stage, reason=""):
        self.active += (stage == "assigned") - (stage == "released")
        self.peak = max(self.active, self.peak)
        event = dict(
            rank=rank,
            stage=stage,
            reason=reason,
            elapsed=round(time.monotonic() - self.start, 3),
            active=self.active,
            peak=self.peak,
            next=NEXT.get(stage, NEXT.get(reason, "")),
        )
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(event) + "\n")


def status(path):
    events = [json.loads(row) for row in path.read_text().splitlines() if row.endswith("}")]
    latest = {r["rank"]: r for r in events if r["stage"] not in {"released", "exit"}}
    end = events[-1]
    count = sum(r["stage"] == "receipt" for r in latest.values())
    return dict(
        active=end["active"],
        peak=end["peak"],
        elapsed=end["elapsed"],
        receipts=count,
        per_hour=round(count * 3600 / max(end["elapsed"], 0.001), 1),
        jobs=list(latest.values()),
    )


class Traced(ProfileOwner):
    def event(self, operation):
        super().event(operation)
        self.trail.emit(self.rank, operation, self.reason)
        if operation in {"blocked", "unknown"} and self.reason == "captcha":
            self.challenges[self.host] += 1

    def checkpoint(self):
        super().checkpoint()
        require(self.fresh())

    async def handle(self, request):
        if self.closed:
            return "Stopped. No further actions."
        if request.get("action") == "submit" and not self.attempted:
            require(await self.version_check())
        return await super().handle(request)


async def pool(
    browser,
    db,
    log,
    scope,
    snapshot,
    docs,
    evidence,
    valid,
    version_check,
    trail,
    pause,
    slots,
    driver,
    fixture=None,
):
    """The offline fixture only supplies intercepted HTTP responses."""
    batch = "owner-" + sha(json.dumps(scope, sort_keys=True).encode())
    require(1 <= slots <= (100 if fixture else 20) and valid())
    jobs = {x["url"]: (i, x) for i, x in enumerate(scope["jobs"], 1)}
    require(len(jobs) == len(scope["jobs"]))
    added = dispatch(db, dict(op="add", batch=batch, items=[dict(url=u) for u in jobs]), log)
    for i, row in enumerate(added, 1):
        if row["batch"] != batch or row["state"] != "not_started":
            trail.emit(i, "locked")
    challenges = Counter()
    retained = []

    async def worker():
        while valid():
            if not fixture and len(retained) + trail.active >= 20:
                return
            claims = dispatch(db, dict(op="claim", batch=batch, capacity=slots, slots=1), log)
            if not claims:
                return
            (j,) = claims
            rank, item = jobs[j["url"]]
            url = item["url"]
            host = urlsplit(url).hostname
            tenant = (
                host,
                urlsplit(url).path.split("/")[1]
                if host in {"jobs.ashbyhq.com", "job-boards.greenhouse.io", "join.com"}
                else "",
            )
            tab = secrets.token_hex(16)
            dispatch(db, dict(op="tab", id=j["id"], tab=tab, claim=j["claim"]), log)
            trail.emit(rank, "assigned")
            ctx = owner = None

            def fresh(tenant=tenant):
                return valid() and challenges[tenant] < 2

            try:
                require(fresh())
                ctx = await browser.new_context(
                    accept_downloads=False, service_workers="block", permissions=[]
                )
                page = await ctx.new_page()
                if fixture:
                    await ctx.set_offline(True)
                    await fixture(ctx, rank, item)
                else:

                    async def restrict(route, page=page, host=host):
                        u = urlsplit(route.request.url)
                        h = u.hostname or ""
                        if (
                            u.scheme != "https"
                            or not h
                            or manual_host(route.request.url)
                            or h.split(".")[-2:-1] in (["linkedin"], ["licdn"])
                            or (
                                route.request.is_navigation_request()
                                and route.request.frame == page.main_frame
                                and h != host
                            )
                        ):
                            return await route.abort()
                        await route.continue_()

                    await ctx.route("**/*", restrict)
                page.set_default_timeout(5000)
                data = docs[rank - 1]
                owner = Traced(
                    db,
                    log,
                    j,
                    page,
                    tab,
                    url,
                    [],
                    PHRASES,
                    pause,
                    authorized_urls={(url, url)},
                    documents=data,
                    rank=rank,
                    briefing="Authorized only for this exact posting after eligibility review. "
                    "Use required approved fields only. No account actions or new permissions.",
                    fresh=fresh,
                    snapshot=snapshot,
                    title=item["title"],
                    listing=item["listing"],
                    country=item["country"],
                    lang=item["lang"],
                    evidence=evidence,
                    review=item.get("review"),
                    letter_for=(url, data["letter"][1]) if "letter" in data else None,
                )
                owner.trail, owner.challenges, owner.host = trail, challenges, tenant
                owner.version_check = version_check
                await driver(owner)
                if not owner.closed:
                    owner.park("technical")
            except Exception:
                reason = "technical" if fresh() else "paused"
                if owner and not owner.closed:
                    owner.park(reason)
                elif owner is None:
                    dispatch(db, dict(op="block", id=j["id"], claim=j["claim"], checkpoint=reason), log)
                    trail.emit(rank, "blocked", reason)
            finally:
                if ctx:
                    if fixture or not owner or (owner.closed and not owner.reason):
                        await ctx.close()
                    else:
                        retained.append(owner)
                trail.emit(rank, "released")

    await asyncio.gather(*(worker() for _ in range(slots)))
    return retained


async def reconcile_visible(owner):
    require(owner.closed and owner.attempted and owner.reason == "unverified")
    require(owner.page is owner.bound_page and owner.context.pages == [owner.page])
    require(urlsplit(owner.page.url).netloc == urlsplit(owner.url).netloc)
    if await challenged(owner.page):
        owner.reason = "captcha"
        owner.event("unknown")
        return
    body = (await owner.page.locator("body").inner_text(timeout=2000)).casefold()
    for phrase in owner.receipts:
        if phrase.casefold() in body and phrase.casefold() not in owner.original:
            require(owner.fresh())
            dispatch(
                owner.db,
                dict(op="reconcile", id=owner.job["id"], result="receipt", stopped=True, evidence=phrase),
                owner.log,
            )
            owner.reason = ""
            owner.event("receipt")
            return


def load_source(root):
    meta = check(root)
    jobs = Path(meta["jobs"])
    paths = [Path(meta["shared"])] + [
        jobs / n
        for n in (
            "application-profile.yaml",
            "field-answer-policy.yaml",
            "document-manifest.yaml",
            "project-evidence.yaml",
            "application-log.jsonl",
        )
    ]
    blobs = {p: p.read_bytes() for p in paths}
    for path, data in blobs.items():
        require(
            data
            == subprocess.check_output(
                ["git", "-C", root, "show", meta["revision"] + ":" + str(path.relative_to(root))]
            )
        )
    shared, profile, policy, manifest, proof = [yaml.safe_load(blobs[p]) for p in paths[:-1]]
    evidence = [
        {k: row[k] for k in ("key", "tags", "action", "limit") if k in row} for row in proof["projects"]
    ]
    return (
        meta,
        paths[-1],
        (shared, profile, policy),
        {x["key"]: x for x in manifest["documents"]["items"]},
        evidence,
        blobs,
    )


def chatgpt():
    proc = subprocess.run(["codex", "login", "status"], capture_output=True, text=True)
    require(proc.returncode == 0 and "ChatGPT" in proc.stdout + proc.stderr)


def still_valid(pause, path, data, grant, granted, expires, blobs):
    try:
        return (
            not pause.exists()
            and expires > time.time()
            and path.read_bytes() == data
            and grant.read_bytes() == granted
            and all(p.read_bytes() == b for p, b in blobs.items())
        )
    except OSError:
        return False


async def launch(args):
    from playwright.async_api import async_playwright

    path = args.scope.resolve()
    data = path.read_bytes()
    scope = json.loads(data)
    keys = validate(scope)
    root = args.source.resolve()
    meta, log, snapshot, manifest, evidence, blobs = load_source(root)
    policy = snapshot[2]["submission"]
    require(
        policy["defaultMode"] == "assisted_review"
        or (
            policy["defaultMode"] == "auto_submit_when_fully_answerable"
            and policy["autoSubmitAllowed"] is True
        )
    )
    require(meta["revision"] == scope["revision"] and not keys.intersection(submitted_keys(log)))
    docs = [documents(item, manifest) for item in scope["jobs"]]
    print(json.dumps(dict(preview=not args.execute, jobs=len(keys), digest=sha(data))), flush=True)
    if not args.execute:
        return
    require(args.execute == sha(data) and args.grant and args.trail and args.chromium)
    chatgpt()
    granted = args.grant.read_bytes()
    grant = json.loads(granted)
    require(grant == {"action": "submit", "digest": args.execute, "expires": scope["expires"]})
    pause = args.trail.with_suffix(".pause")

    def valid():
        return still_valid(pause, path, data, args.grant, granted, scope["expires"], blobs)

    async def current():
        return valid() and await asyncio.to_thread(check, root) == meta and valid()

    require(valid() and not args.trail.with_suffix(".close").exists())
    args.trail.touch(mode=0o600, exist_ok=False)
    trail = Trail(args.trail)
    db = sqlite3.connect(ledger_path(), timeout=30)
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=False, executable_path=args.chromium)
        held = await pool(
            browser,
            db,
            log,
            scope,
            snapshot,
            docs,
            evidence,
            valid,
            current,
            trail,
            pause,
            args.slots,
            lambda owner: run_one(owner, 360),
        )
        if held:
            print(
                "Manual drafts retained. Review status. Create the trail's .close sibling to close.",
                flush=True,
            )
            while browser.is_connected() and not args.trail.with_suffix(".close").exists():
                await asyncio.sleep(1)
                # Read only the original same-host page. Never refresh or retry.
                for owner in held:
                    if not (
                        owner
                        and owner.attempted
                        and owner.reason == "unverified"
                        and owner.fresh()
                        and not owner.page.is_closed()
                    ):
                        continue
                    try:
                        await reconcile_visible(owner)
                    except Exception:
                        continue
        await browser.close()


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scope", nargs="?", type=Path)
    parser.add_argument("--source", type=Path, default=Path.home() / "Repos/self-source")
    parser.add_argument("--execute", metavar="APPROVED_SHA256")
    parser.add_argument("--grant", type=Path)
    parser.add_argument("--trail", type=Path)
    parser.add_argument("--chromium")
    parser.add_argument("--slots", type=int, default=20)
    parser.add_argument("--status", type=Path)
    parser.add_argument("--watch", action="store_true")
    parser.add_argument("--pause", type=Path)
    args = parser.parse_args()
    if args.pause:
        args.pause.with_suffix(".pause").touch()
        return
    if args.status:
        while True:
            if args.watch:
                report = status(args.status)
                print("\033[2J\033[H", end="")
                print(
                    "Active {active}  Peak {peak}  Confirmed {receipts}  Elapsed {elapsed}s  Observed {per_hour}/h".format(
                        **report
                    )
                )
                print("Rank  Last s   Stage              Reason             Next step")
                for row in report["jobs"]:
                    print("{rank:4}  {elapsed:7.1f}  {stage:18} {reason:18} {next}".format(**row))
            else:
                print(json.dumps(status(args.status), indent=2), flush=True)
            if not args.watch:
                return
            time.sleep(1)
    else:
        require(args.scope)
        asyncio.run(launch(args))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.exit("Stopped safely: " + type(exc).__name__ + ". Check authorization, source and status.")
