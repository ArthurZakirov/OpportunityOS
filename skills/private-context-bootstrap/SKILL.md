---
name: private-context-bootstrap
description: Bootstrap private, remote-backed user context onto a fresh machine for opportunity workflows without committing personal data to public repositories.
---

# Private Context Bootstrap

## Purpose

Use this skill when an agent needs private user data that must be available across machines, but must not be hardcoded into public skills, prompts, logs, or repositories.

This skill defines how to locate and validate a current private checkout.

## Core Principle

Skills are public process definitions. Private data lives outside public skill folders.

## Architecture

Use three layers:

1. Public skill repository: generic skills, schemas, fake examples, scripts, and documentation. No real personal values.
2. Private remote data repository: private YAML, JSONL logs, document manifests, criteria, and external document references.
3. Secret manager: bootstrap secrets and encryption keys.

Recommended default:

- Private Git repository for versioned private data.
- `age` + `sops` for encrypted YAML/JSON files.
- Keep PDF binaries in approved external storage.
- Bitwarden Secrets Manager stores the private repo URL if needed, the `age` private key, optional access tokens, and optional bootstrap environment variables.

Do not rely on untracked local files as the only source of truth.

## 🔎 Application checkout

For job applications use one trusted private Git checkout. Set `SELF_SOURCE_REPO` to its root, defaulting to `~/Repos/self-source`. Never use materialized caches or individual file overrides as application sources.

1. If absent, locate the approved private remote through `SELF_SOURCE_REMOTE` or the user. Clone only into an absent destination. Never overwrite local work.
2. Verify the checkout with `uv run --script scripts/check_context.py` from this skill’s directory. Stop if the check is unavailable or fails.

   **Alternative from the repository root.** Run `./scripts/bootstrap-private-context.sh` to perform the same check.

3. Read the verified checkout directly. If encrypted files require separate provisioning, stop until a supported source is available. Resolve only requested documents through the manifest.

## Never Do This

- Never commit decrypted private files to a public repository.
- Never print full private profiles into terminal logs unless explicitly requested.
- Never paste secrets, personal data, or private PDFs into public files.
- Never assume files exist on a fresh machine.
- Never invent missing private values.
- Never silently overwrite private data without making a backup.

## Expected Local Layout

After bootstrap:

```text
$SELF_SOURCE_REPO/
  shared/
    personal-profile.yaml
  job-applications/
    application-profile.yaml
    document-manifest.yaml
    field-answer-policy.yaml
    application-log.jsonl

```

`shared/personal-profile.yaml` must follow the `bitwarden-personal-profile` schema. Domain folders reference it instead of duplicating identity, contact, address, employment, housing, or generic form facts.

Filenames may differ. Agents must use references and manifests, not hardcoded filenames.

## Required Checks

Before any workflow uses private data:

1. Confirm profile file exists.
2. Confirm shared personal profile exists and follows the Bitwarden personal profile shape.
3. Confirm document manifest exists.
4. Confirm field policy exists.
5. Confirm referenced document paths exist if needed.
6. Validate schemas.
7. Report missing files clearly.

## Output

Return verified private repo path and revision, profile file status, document manifest status, field policy status, document availability summary, validation errors, and next manual action.
