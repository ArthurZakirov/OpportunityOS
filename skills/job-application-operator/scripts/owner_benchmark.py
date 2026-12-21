# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright>=1.48", "pyyaml>=6"]
# ///
"""Isolated browser benchmark. Never opens a real portal or operational database."""

import argparse
import asyncio
from collections import Counter
import json
from pathlib import Path
import sqlite3
import tempfile
import time

from playwright.async_api import async_playwright
from owner_run import Trail, pool, status, sha, validate, chatgpt
from application_owners import run_one, require

TYPES = ("personio", "ashby", "greenhouse", "workday", "join", "deloitte", "delayed")
DOMAINS = (
    "example.jobs.personio.com",
    "jobs.ashbyhq.com",
    "job-boards.greenhouse.io",
    "example.myworkdayjobs.com",
    "join.com",
    "de-job.deloitte.com",
    "slow.invalid",
)


def snapshot():
    fields = {
        "person.name": "Full name",
        "contact.email": "Email",
        "address.addressLocality": "City",
        "languages.german": "German proficiency",
        "languages.english": "English proficiency",
        "legal.workAuthorization.DE": "Are you authorized to work in Germany?",
        "legal.visaSponsorshipNeeded.DE": "Do you require visa sponsorship?",
        "preferences.otherJobsAtSameEmployer": "Consider me for other jobs",
        "compensation.expectations.byContext.job_applications": "Annual base salary",
    }
    items = [
        dict(
            canonicalKey=k,
            aliases=[v],
            fieldClass="confirmed",
            autoFill=True,
            valueRef=k.replace(".DE", ".byCountry.DE"),
        )
        for k, v in fields.items()
    ]
    return (
        dict(
            person=dict(name="Sample Candidate"),
            contact=dict(email="test@example.invalid"),
            address=dict(addressLocality="Example"),
        ),
        dict(
            preferences=dict(locations={"remote": True}, otherJobsAtSameEmployer=True),
            languages=dict(german="native", english="professionally_fluent_spoken_and_written"),
            legal=dict(
                workAuthorization=dict(byCountry=dict(DE=True)),
                visaSponsorshipNeeded=dict(byCountry=dict(DE=False)),
            ),
            compensation=dict(
                expectations=dict(
                    byContext=[
                        dict(
                            context="job_applications",
                            autoFill=True,
                            currency="EUR",
                            unit="gross_annual_base",
                            value=50000,
                        )
                    ]
                )
            ),
        ),
        dict(fieldPolicies=dict(items=items), roleFilters=dict(locationRules={})),
    )


def scenario(i, n):
    if i > n - 6:
        return ["challenge", "challenge", "unknown", "unsupported", "login", "postcheck"][i - (n - 5)]
    return TYPES[(i - 1) % len(TYPES)]


def job(i, n):
    kind = scenario(i, n)
    host = DOMAINS[TYPES.index(kind)] if kind in TYPES else f"{kind}.invalid"
    return dict(
        title=f"Sample role {i}",
        url=f"https://{host}/job/{i}",
        country="DE",
        lang="en",
        listing="Eligible remote synthetic job. Offline fixture.",
        authorized=True,
        portal_permitted=True,
    )


def form(i, kind):
    first = '<label>Full name<input required name="person"></label>'
    file = '<label>Resume<input required name="cv" type="file"></label>'
    submit = '<button type="submit">Submit application</button>'
    html = f"<h1>Sample role {i}</h1>"
    if kind == "challenge":
        return html + "Verify you are human"
    if kind == "login":
        return html + '<form><input type="password"></form>'
    if kind == "workday":
        return (
            html
            + """<form><label>City<input name="city" required></label>
        <button type="button" onclick="advance()">Next</button></form>
        <script>function advance(){let f=document.querySelector('form');
        let city=f.city.value; f.innerHTML='<div>Review: '+city+'</div><label>Email<input name="mail" type="email" required></label><button type="submit">Submit</button>'}</script>"""
        )
    fields = {
        "ashby": '<label>English proficiency<select required name="language"><option value="">Select</option><option>Professionally fluent</option><option>Native</option></select></label>',
        "greenhouse": '<fieldset><legend>Do you require visa sponsorship?</legend><label>Yes<input type="radio" name="sponsor" value="Yes" required></label><label>No<input type="radio" name="sponsor" value="No" required></label></fieldset>',
        "join": '<label>Annual base salary<input name="salary" type="number" required></label>',
        "deloitte": '<label>Consider me for other jobs<input type="checkbox" required name="other"></label>',
        "unsupported": '<label>Undocumented certification<input required name="unknown"></label>',
        "personio": '<label>Email<input required type="email" name="email"></label>',
    }
    return html + "<form>" + first + fields.get(kind, "") + file + submit + "</form>"


async def deterministic(owner):
    async def action(op, **params):
        return await owner.handle(dict(action=op, **params))

    info = await action("open")
    while not owner.closed:
        if not info["controls"] or info["inventory"]["password"]:
            owner.park("login" if info["inventory"]["password"] else "missing_answer")
            break
        await action("prepare")
        n, kind, *_ = info["controls"][-1]
        info = await action(kind, control=n)
        if kind == "submit":
            await action("verify")


async def bench(args, root):
    n = args.count
    require(n >= 13)
    jobs = [job(i, n) for i in range(1, n + 1)]
    scope = dict(version=1, action="submit", jobs=jobs, expires=time.time() + 1800)
    validate(scope)
    for bad in [
        dict(scope, jobs=jobs + [jobs[0]]),
        dict(scope, expires=0),
        dict(scope, jobs=[dict(jobs[0], authorized=False)]),
    ]:
        try:
            validate(bad)
        except ValueError:
            continue
        raise AssertionError
    docs = []
    for i in range(1, n + 1):
        path = root / f"sample-{i}.pdf"
        path.write_bytes(f"offline-{i}".encode())
        docs.append({"resume": (path, sha(path.read_bytes()))})
    db = sqlite3.connect(root / "temp.db")
    log = root / "history"
    log.touch()
    hits = Counter()

    async def intercept(ctx, rank, item):
        kind = scenario(rank, n)

        async def route(r):
            if r.request.url != item["url"]:
                return await r.abort()
            script = """<script>document.querySelector('form')?.addEventListener('submit',async e=>{
              e.preventDefault();const f=new FormData(e.target);let doc=f.get('cv');
              if(doc) f.set('cv',await doc.text());const r=await fetch(location.href,{method:'POST',
              body:JSON.stringify(Object.fromEntries(f))});document.body.innerText=await r.text()})</script>"""
            if r.request.method == "GET":
                return await r.fulfill(content_type="text/html", body=form(rank, kind) + script)
            hits[rank] += 1
            payload = json.loads(r.request.post_data)
            expected = {"person": "Sample Candidate", "cv": f"offline-{rank}"}
            if kind == "workday":
                expected = {"mail": "test@example.invalid"}
            expected.update(
                {
                    "ashby": {"language": "Professionally fluent"},
                    "greenhouse": {"sponsor": "No"},
                    "personio": {"email": "test@example.invalid"},
                    "join": {"salary": "50000"},
                    "deloitte": {"other": "on"},
                }.get(kind, {})
            )
            if kind == "delayed":
                await asyncio.sleep(0.8)
            response = {"postcheck": "CAPTCHA verification failed", "unknown": "Processing"}.get(
                kind, "Thank you for your application"
            )
            await r.fulfill(body=response if expected == payload else "Invalid")

        await ctx.route("**/*", route)

    async def current():
        return True

    if args.agents:
        chatgpt()
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(executable_path=args.chromium)
        trail = Trail(root / "trail")
        await pool(
            browser,
            db,
            log,
            scope,
            snapshot(),
            docs,
            {},
            lambda: True,
            current,
            trail,
            root / "pause",
            args.slots,
            (lambda owner: run_one(owner, 180)) if args.agents else deterministic,
            intercept,
        )
        await browser.close()
    report = status(trail.path)
    report.update(
        mode="codex" if args.agents else "deterministic",
        jobs_requested=n,
        duplicates=sum(v - 1 for v in hits.values()),
        attempts=sum(hits.values()),
        cases=dict(Counter(scenario(i, n) for i in range(1, n + 1))),
        ledger=dict(db.execute("SELECT state,count(*) FROM jobs GROUP BY state")),
        events=[json.loads(s) for s in trail.path.read_text().splitlines()],
    )
    db.close()
    with args.output.open("x") as f:
        json.dump(report, f, indent=2)
    print({k: v for k, v in report.items() if k not in ("jobs", "events")})
    require(
        not report["duplicates"]
        and report["receipts"] == n - 6
        and report["ledger"].get("submission_unknown") == 2
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--chromium", required=True)
    parser.add_argument("--count", type=int, default=120)
    parser.add_argument("--slots", type=int, default=20)
    parser.add_argument("--agents", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(bench(parser.parse_args(), Path(tmp)))
