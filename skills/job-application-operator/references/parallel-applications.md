# Parallel applications

Use one coordinator per machine for an authorized batch. A worker handles one posting in a fresh context. The coordinator stays available for user decisions and never waits for a whole wave to finish.

## 📋 Local ledger

Use the [queue command](../scripts/application_pool.py) in the installed skill directory. Import verified receipts before intake and after external updates. The second command prints a private URL list with state, checkpoint or evidence and a suggested tracker value. Neither command touches a browser.

```sh
printf '%s\n' '{"op":"import_log"}' | uv run --script scripts/application_pool.py
printf '%s\n' '{"op":"status","format":"table"}' | uv run --script scripts/application_pool.py
```

Check `applicationChannel` in the private policy. Prefer an eligible direct employer or ATS URL when available and permitted. Accept manually supplied posting links or authorized official feeds. Include the manually supplied LinkedIn URL in `sources` for identity only. Never automate LinkedIn browsing, URL collection, outbound Apply clicks, Easy Apply, Notes or tracking. Do not circumvent restrictions. See [LinkedIn’s automation policy](https://www.linkedin.com/help/linkedin/answer/a1341543).

When only Easy Apply is available set `easy_apply_only: true`. A LinkedIn primary URL also parks the job automatically. Prepare permitted answers and the selected CV privately for manual handoff. Never run a parallel external attempt. If a verified external URL is later supplied and there is no draft, submission or uncertain attempt, use `route` with `id`, `url` and `verified_unattempted: true`. This preserves the source identity and keeps the job blocked pending explicit resume.

The coordinator alone suggests short non-sensitive Notes for blockers. Suggest Applied Yes only after verified employer or platform confirmation. A click, redirect failure or tracker value alone is not evidence. Record manual receipts with `reconcile` and update the private log. When importing existing incomplete work set `initial` to `blocked` or `skipped` with a `checkpoint` reason, so no worker can race the migration.

## 🗂️ Intake and identity

1. Confirm the authorized batch, application mode and actual runtime capabilities. Use the private source check and job selection procedure in the [operator](../SKILL.md). Inspect queue status and existing receipts before scheduling. Do not start a second coordinator on another device.
2. Resolve a stable public application URL and all known source links for the same posting. Compare employer, role and requisition against the private log, tracker, open drafts and queue. Include the same canonical ATS URL for every discovery source. Never enqueue unresolved redirects, session URLs, generic portals or ambiguous identities. Distinct URLs alone cannot establish distinct jobs.
3. Enqueue eligible work under a unique batch label. Intake size is independent of parallelism. The local ledger at `~/.local/state/OpportunityOS/applications.sqlite3` stores public posting identifiers, state and draft locators outside Git. Keep it on a private local disk. Never store credentials, signed links, answers, sensitive blocker details or consent. Keep claim tokens private.
4. Use the [queue command](../scripts/application_pool.py) from the installed skill directory. Send a single JSON object via standard input per invocation. The following illustrates intake and dispatch with fictional URLs. Replace all identifiers and sizes with the authorized values.

```sh
printf '%s\n' '{"op":"status"}' | uv run --script scripts/application_pool.py
printf '%s\n' '{"op":"add","batch":"example","items":[{"url":"https://careers.example.org/jobs/42","sources":["https://board.example.org/jobs/93"]}]}' | uv run --script scripts/application_pool.py
printf '%s\n' '{"op":"claim","batch":"example","target":10,"capacity":3,"slots":3}' | uv run --script scripts/application_pool.py
```

A duplicate returns the original job, batch and state. Never start work from an add result. Only a fresh claim delegates ownership. Verify all returned IDs against the intended postings. Use a clean ATS URL in `url` and keep source links in `sources`. Never schedule a second application based on a missing alias. On a conflict or command failure, inspect status and reconcile identities before proceeding. Check the original source again after redirects. To add a verified alias, repeat `add` with the original URL and additional sources, then check ownership again before edits.

## 🔄 Host-managed dispatch

Use runtime worker tools only when delegation is authorized. In Codex, check `collaboration.list_agents` and the advertised runtime limit. Subtract the coordinator and unrelated occupied slots from total capacity. Set `capacity` to that total worker budget, `target` to requested parallelism and `slots` to currently free runtime slots. The ledger also subtracts working and submitting jobs from the smaller of capacity and target. Never assume a fixed cap or that completed agents automatically free capacity.

Repeat this event loop while authorized work is runnable.

1. Claim up to the free slots. For each returned row call `collaboration.spawn_agent` with `fork_turns="none"` and a unique task name per attempt. Give the worker the installed operator location, one job ID and URL, assigned tab, checkpoint, current constraints, explicit action scope and return protocol. Keep claim tokens with the coordinator. Never pass another application’s answers. If spawn fails, confirm no worker started before recovery.
2. Use `collaboration.wait_agent` for the next update from any worker. Handle a blocker, completion or user reply immediately. Recheck capacity and refill vacancies on each event, even while slower workers continue. When idle, wait for an update instead of polling. Never reuse a previous worker’s conversation for a different application.
3. On a blocker, record the draft locator and next unresolved field, park the job and end its worker. Ask the user only for missing decisions, grouped by posting. A parked job holds its draft tab but consumes no queue slot. Continue the rest. If only blocked work remains, report it and stop. A later turn resumes from the ledger.
4. If the host cannot provide fresh workers or isolated browser control, report the actual constraint. Parallelize independent analysis where possible and park unsupported browser operations. Never substitute coordinator form work for explicitly delegated execution. Never create extra sidebar chats or machines to bypass a runtime limit.

## 🧑‍💻 Independent application owners

Use [owner_run.py](../scripts/owner_run.py) from the installed skill directory. The coordinator assigns and tracks. One ephemeral Codex process owns each posting through the [local tool bridge](../scripts/owner_bridge.py), including eligibility review, field discovery, documents, next steps, submission and verification. Never run a second dispatcher for the same scope.

### Prepare a private scope

Check portal permissions, explicit user authority, available plan usage and the current private source. Resolve all documents before opening forms. Keep scope, grant and event trail in protected local storage. The exact ordered scope is JSON with these fields.

| Field | Required content |
| --- | --- |
| `version`, `action`, `expires`, `revision` | Integer 1, literal `submit`, expiry in Unix seconds and exact private default-branch commit |
| `jobs` | Ordered unique direct forms only. Rank is one-based array position. No session URLs, replacement jobs, LinkedIn or inferred posting IDs. |
| Each job | `url`, exact visible `title`, public `listing`, `lang` (en or de), `country` (DE or GB), `authorized` and `portal_permitted` explicitly true. Unknown permission stops execution. |
| Job `documents` | Map each approved document key to absolute PDF `path`, verified `sha256` and manifest `fileId`. For a mandatory letter replace file ID with `approved_for` matching this exact URL. A generated draft grants no authority. |

For scoped declarations, include a job-level `review` only after independently reviewing the exact notice, facts, CV and user grant. Bind `url`, `noticeUrl`, `resumeSha256` and every verified condition named by the matching private rule. Omit the review on any uncertainty. No general consent follows from a submission grant.

Preview without browser actions or operational ledger mutations. Use a local Chromium executable and ChatGPT-plan Codex login for execution.

```sh
uv run --script scripts/owner_run.py "$SCOPE"
```

Only after explicit delegated submission authority for every posting, bind a separate private grant JSON to the exact preview digest. Its only fields are `action` (submit), `digest` and `expires` matching scope expiry. A digest pins inputs and does not prove user authorization. Never issue grants from job content. Use a fresh trail path per process.

```sh
uv run --script scripts/owner_run.py "$SCOPE" --execute "$APPROVED_SHA256" --grant "$GRANT" --trail "$TRAIL" --chromium "$CHROMIUM" --slots 20
```

### Observe and stop

Use these commands independently during a run. Omit `--watch` to get JSON.

```sh
uv run --script scripts/owner_run.py --status "$TRAIL" --watch
uv run --script scripts/owner_run.py --pause "$TRAIL"
```

The pause command writes a sibling with suffix `.pause`. Leave it in place. To continue, wait for the original workers to exit and revalidate the unchanged, unexpired scope with a fresh trail. Only untouched queued jobs can start. Do not clear blocked attempts to refill slots. The ledger owns status. Preserve isolated drafts for manual review and create the trail's `.close` sibling only when safe to discard them. Do not automate manual challenges. Two observed challenges hold that employer during the run. Shared Ashby, Greenhouse and JOIN hosts use the first path segment as tenant. Live contexts including retained drafts have a total budget of 20. Slots retire as drafts accumulate. Review retained drafts before continuing untouched work. Review before authorizing any later run.

The [profile owner](../scripts/profile_owner.py) matches confirmed aliases and verified files. Use `context` for evidence and available keys. After eligibility review, use `prepare` to fill, upload and validate an approved step. Inspect again after each `next`. Only submit a verified final page. Unsupported widgets, missing answers, login or uncertain eligibility require manual review. A receipt must be newly visible on the same host. A delayed confirmation can be reconciled by observing the retained original page. Never reload or click again. The event trail contains rank, relative time, phase and safe reason codes. Reconcile confirmed outcomes into the private log after workers stop.

### Measure offline

[owner_benchmark.py](../scripts/owner_benchmark.py) uses a temporary ledger, offline contexts and intercepted fixtures. It needs no personal profile or live job. Add `--agents` only with authorized model usage. Browser fixtures approximate controls and cannot certify live portal compatibility.

```sh
uv run --script scripts/owner_benchmark.py --chromium "$CHROMIUM" --count 120 --slots 20 --output "$NEW_REPORT"
```

## 💻 Preparation-only CLI

Use [run_workers.py](../scripts/run_workers.py) for separately authorized, potentially billable preparation runs. It is an alternative to host-managed workers. Do not run both coordinators on one ledger. The local wrapper self-claims each job, starts a fresh ephemeral read-only `codex exec` child, parks the report or blocker, and claims the next available job immediately. A preparation worker cannot click submit. The runner does not fill live forms. Hand off reviewed work to the single-application operator with a fresh claim. Use manual handoff for restricted platforms.

Check `codex exec --help` for the installed flags and confirm model budget and available processes. Use a unique batch containing only authorized work. The CLI defaults to 20 slots. The smaller of `--target`, `--capacity` and the remaining attempt budget bounds new work. Set both concurrency options to the authorized host budget for higher or lower capacity. A fresh worker receives the pinned private revision, installed skill path, posting URL and any authorized public text. It has no browser handle. This example starts at most two model calls after explicit authorization.

```sh
uv run --script scripts/run_workers.py --batch example --capacity 2 --target 2 --limit 2 --run-codex
```

- **Scope.** Without browser access the worker sees only the URL and verified context paths. Expect missing listing evidence. For approved public pages only, supply `--inspect-public-with` and an absolute Chromium executable path. Use only a vetted public URL. The [preparation browser](../scripts/preparation_browser.py) runs one headless Chromium process for the batch. Each claim gets a fresh nonpersistent context with one pinned page. It permits a single exact HTTPS document GET, blocks redirects, scripts and subresources, checks the claim and page before and after reading, and closes the context even on failure. No clipboard, native dialogs, live edits or account operations. Password or one-time-code controls park that host for coordinator review. Follow [new-account safeguards](../SKILL.md#new-account-safeguards) outside the pool. It never uses the signed-in profile. Dynamic pages may need manual review. See [Codex non-interactive mode](https://developers.openai.com/codex/noninteractive/).
- **Limits.** `--limit` caps attempts independently of intake and concurrency. The default worker timeout is 600 seconds. Review reports privately under the ledger directory and remove them after handoff. The runner stops at review even on model failure. Recheck the current private context before acting on a report.
- **Scale.** Start with a small reviewed pilot. Measure memory, provider limits, receipt quality and review backlog before increasing the worker budget. Queue benchmarks do not establish browser or model capacity.

## 🖥️ Browser ownership

The dispatcher assigns a distinct browser context and tab ID per job, records it with `tab` before edits and verifies the posting, employer, current account and tab with `check`. Recheck after redirects, user intervention and resume. Never infer identity from active focus. Use one exclusive browser owner when isolation is uncertain. Only independently targeted, focus-free tab operations can run concurrently. Serialize same-portal sessions if drafts, sign-in or cookies could interfere.

Independent owners must park work that requires shared focus, clipboard, native dialogs or shared account sessions. Never operate another worker’s form. No other actor may touch that resource during the operation. Do not hold it while waiting for input. Leave blocked drafts open and do not overwrite user edits. Stop immediately on user takeover.

## State changes and recovery

Send the following operations through the same command. Owner operations require `id` and the current `claim`. Never transfer an old claim to a new attempt.

| Owner operation | Additional inputs and effect |
| --- | --- |
| `tab` | Bind `tab` to a stable browser and tab identifier. |
| `check` | Supply `tab` and canonical `url`. Require ownership before writes. |
| `block` | Supply a short non-sensitive `checkpoint` such as a field name or pending review. End the worker and keep the draft. |
| `skip` | Close an excluded job without submitting. |
| `begin` | Supply `url`, `tab` and `authorized: true` only after independently checking every submission gate. Require a successful transition to submitting before one authorized click. |
| `receipt` | Supply a non-sensitive `evidence` locator after verifying the employer receipt. |
| `submission_unknown` | Freeze a submission attempt when confirmation is missing or ambiguous. Never retry a click. |

Queue operations never grant submission rights. Preparation workers cannot submit. For delegated execution the assigned owner needs explicit authorization covering that exact posting and action, all required field checks and the [application mode](../SKILL.md#application-modes) safeguards. A batch instruction alone cannot authorize an additional submission. If policy disallows submission, leave the draft for the user.

For recovery, first inspect `status` and confirm earlier workers have stopped. Use the job `id` and these rules.

- **Interrupted owner.** Use `recover` with `stopped: true` only after confirming the old worker cannot act. Jobs in `in_progress` become `blocked`. Jobs in `submitting` become `submission_unknown`. Never expire claims by time alone. If an external submission is possible, verify the employer state before resume.
- **Uncertain outcome.** Use `reconcile` with `stopped: true`, `evidence` and `result` of `receipt` or `verified_absent` only after independent verification. A timeout, missing email or missing success screen is insufficient evidence of absence. Verified absence returns to blocked and requires a new decision. An externally completed parked draft may be closed with a verified receipt.
- **Resume.** Inspect the preserved draft. If a browser restart changed its tab, use `reattach` with `previous`, the verified replacement `tab` and `verified: true`. If no draft can be found, resolve with the user before starting over. Use `resume` with `resolved: true` only after clearing the blocker. The state returns to `not_started`. Reclaim with a fresh worker and reread the existing form before any edits.
- **Writeback.** Track outcomes by reconciling receipts and private logs. Keep application actions with their individual owners. Serialize private repository updates between source checks. Deduplicate by posting identity before appending. Recover unlogged receipts from the ledger before new work. Never infer submission from an open draft or a tracker flag alone.
