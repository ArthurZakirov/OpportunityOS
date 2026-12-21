# /// script
# requires-python = ">=3.10"
# dependencies = ["PyYAML>=6,<7"]
# ///
"""Verify one current checkout without printing private values."""
import json
import os
from pathlib import Path
import subprocess

import yaml


def check(root):
    def git(*args):
        return subprocess.check_output(
            ["git", "-C", root, *args], text=True, stderr=subprocess.DEVNULL,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"}, timeout=60,
        ).strip()

    if Path(git("rev-parse", "--show-toplevel")).resolve() != root:
        raise ValueError
    branch = git("symbolic-ref", "HEAD")
    if git("status", "--porcelain"):
        raise ValueError
    advertised = git("ls-remote", "--symref", "origin", "HEAD").splitlines()
    if advertised[0].split() != ["ref:", branch, "HEAD"]:
        raise ValueError
    revision = advertised[1].split()[0]
    if git("rev-parse", "HEAD") != revision:
        git("fetch", "origin", branch)
        if git("rev-parse", "FETCH_HEAD") != revision:
            raise ValueError
        git("merge", "--ff-only", revision)
    if git("rev-parse", "HEAD") != revision:
        raise ValueError

    jobs = root / "job-applications"

    def read(path, *keys):
        if path.resolve() != path or path.read_bytes() != subprocess.check_output(
            ["git", "-C", root, "show", f"{revision}:{path.relative_to(root).as_posix()}"],
            stderr=subprocess.DEVNULL,
        ):
            raise ValueError
        data = yaml.safe_load(path.read_bytes())
        if not isinstance(data, dict) or any(not data.get(key) for key in keys):
            raise ValueError
        return data

    profile = read(jobs / "application-profile.yaml", "personalProfileRef")
    shared = root / "shared/personal-profile.yaml"
    if (jobs / profile["personalProfileRef"]).resolve() != shared:
        raise ValueError
    read(shared, "person", "contact")
    policy = read(jobs / "field-answer-policy.yaml", "submission", "fieldPolicies")
    manifest = read(jobs / "document-manifest.yaml", "documents")
    for group in (policy["fieldPolicies"], manifest["documents"]):
        if not isinstance(group["items"], list) or not group["items"]:
            raise ValueError
    if not isinstance(policy["submission"]["autoSubmitAllowed"], bool):
        raise ValueError
    return {"root": str(root), "revision": revision, "shared": str(shared), "jobs": str(jobs)}


if __name__ == "__main__":
    try:
        repo = os.environ.get("SELF_SOURCE_REPO", "~/Repos/self-source")
        if not repo.strip():
            raise ValueError
        print(json.dumps(check(Path(repo).expanduser().resolve())))
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError, yaml.YAMLError):
        raise SystemExit("Stop: verify self-source access, clean default branch and required YAML. No fallback.")
