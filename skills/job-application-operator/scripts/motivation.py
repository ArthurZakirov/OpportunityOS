# /// script
# requires-python = ">=3.10"
# dependencies = ["PyYAML>=6,<7"]
# ///
"""Route a motivation prompt and locate evidence without printing personal facts."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

import yaml

sys.dont_write_bytecode = True
from check_context import check


def lookup(ctx, required, terms):
    if required == "optional":
        return {"action": "skip"}
    if required != "required":
        return {"action": "review_requiredness"}
    jobs = Path(ctx["jobs"])

    def read(name):
        if not name or Path(name).name != name or not name.endswith(".yaml"):
            raise ValueError
        data = subprocess.check_output(
            ["git", "-C", ctx["root"], "show", f"{ctx['revision']}:job-applications/{name}"],
            stderr=subprocess.DEVNULL,
        )
        return yaml.safe_load(data)

    policy = read("field-answer-policy.yaml")
    rule, = (r for r in policy["customQuestionPolicies"]["items"]
             if r["canonicalKey"] == "why_this_company")
    if rule["strategy"] != "draft_if_required":
        return {"action": "review_policy"}
    name = rule["drafting"]["evidenceFile"]
    index = read(name)
    cv = index["sources"]["cv"]
    docs = read("document-manifest.yaml")["documents"]["items"]
    selected, = (d["remoteSource"] for d in docs if d["key"] == cv["manifestKey"])
    if not cv["sha256"] or any(cv[k] != selected[k] for k in ("url", "sha256")):
        raise ValueError
    terms = list(dict.fromkeys(t.strip().casefold() for t in terms if t.strip()))
    matches = [
        [p["key"] for p in index["projects"] if term in
         {tag.casefold() for tag in p["tags"]} and p["action"] and p["limit"]]
        for term in terms
    ]
    return {"action": "draft_for_review" if any(matches) else "check_sources",
            "index": str(jobs / name), "matches": matches, "revision": ctx["revision"]}


def measure(text, limit, single_line):
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    length = len(text)
    return {"characters": length, "fits": bool(text.strip()) and
            (limit is None or length <= limit) and not (single_line and "\n" in text)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["optional", "unknown", "required", "measure"])
    parser.add_argument("terms", nargs="*")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--single-line", action="store_true")
    args = parser.parse_args()
    try:
        if args.mode == "measure":
            result = measure(sys.stdin.read(), args.limit, args.single_line)
        else:
            repo = os.environ.get("SELF_SOURCE_REPO", "~/Repos/self-source")
            if not repo.strip():
                raise ValueError
            result = lookup(check(Path(repo).expanduser().resolve()), args.mode, args.terms)
        print(json.dumps(result))
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError, yaml.YAMLError):
        raise SystemExit("Stop: verify current private policy, evidence index and selected CV.")
