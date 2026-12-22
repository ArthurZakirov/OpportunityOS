---
name: job-application-operator
description: Coordinate parallel job applications with independent workers and continuous refill. Run schema-driven, remote-backed, human-configurable job application workflows with field inventory, safe autofill, document upload, learning, logging, and optional autonomous submission when policy allows.
---

# Job Application Operator

## Purpose

Use this skill when applying to jobs, inspecting application forms, filling application fields, uploading documents, saving learned answers, or logging application outcomes.

For batches or parallel work, follow [Parallel applications](references/parallel-applications.md) before opening forms. Use the [owner CLI](scripts/owner_run.py) for exact-scope delegation. Start with preview. Never generate per-posting dispatcher scripts or relay private answers through another chat. The coordinator dispatches one posting per fresh worker and refills free slots on completion or blockage. Each worker uses the single-application workflow below. For delegated execution the coordinator assigns jobs and tracks outcomes only. Each authorized worker owns one isolated application through receipt verification. Keep shared logs serialized. CLI wrappers manage their own queue claims. Check the existing queue and private submission history for duplicates even on a single-job handoff.

## 🔎 Verify the private source

Before every application or answer lookup, run [check_context.py](scripts/check_context.py) from this skill directory. It requires Git and uv and can fast-forward a clean default branch.

```sh
uv run --script scripts/check_context.py
```

Use the user's trusted private self-source checkout (`SELF_SOURCE_REPO`, default `~/Repos/self-source`). On failure stop, report the blocker and use `private-context-bootstrap` for setup if needed. Never substitute cached files, individual path overrides, examples, old logs or remembered answers.

From the verified revision, read only the required fields in this order.

1. Read `field-answer-policy.yaml` under the returned `jobs` path. Apply submission limits, review defaults and role filters before selecting answers. A denial overrides any permission.
2. Read `application-profile.yaml` there and follow `personalProfileRef` to the verified shared profile for shared fields. Match aliases by meaning, country and response format. Resolve dotted references through mappings and named list entries by context or key.
3. Apply explicit confirmed or delegated rules only within scope. Reconfirm stale, unknown, conflicting or uncovered values before use. A stored fact alone never authorizes filling. Respect `autoFill: false` even for confirmed answers. When `requiredOnly: true`, permission applies only to mandatory fields. Compute date rules at use time.
4. For uploads, read `document-manifest.yaml` there. Respect exclusions, exact remote IDs, version and combination constraints before label matching. Never substitute an archive or same-name file. Verify required content before upload.
5. Use `application-log.jsonl` in the same private directory for outcomes. Persist authorized updates through the private repository workflow. Never publish private values or document binaries.

## Job selection

For discovery, shortlisting, ranking and application handoff, run the private source check above. Read only `roleFilters` from the verified field policy and the application profile fields referenced by those filters. Resolve `jobSelection.targetBaseRef` by context when present. Keep private preferences out of public searches and shared notes.

Apply these steps before shortlisting and again before opening an application form.

1. Inspect the listing for actual duties, level, employment type, eligible arrangements, mandatory experience and compensation basis. Distinguish the role from other people mentioned. Record the decisive wording or missing evidence privately.
2. Apply private exclusions and scoped exceptions. Compare required minimums separately from preferences and range maxima. Keep advertised base pay separate from variable and total pay. When onUnknownAttendance is proceed_and_clarify_later, advance otherwise eligible roles with unspecified office frequency. Never promise a schedule or waive a confirmed limit.
3. Return `skip` for exclusions, `review` for material unresolved eligibility and `eligible` for matches. Follow the private policy for unknown pay and other missing details. Only eligible roles advance. Never let a score, tracker status or prior decision override a filter.
4. If the private source is unavailable, stop personalized selection. Public research alone cannot establish eligibility. Selection never authorizes submission.

## Separation Of Concerns

The skill contains process rules, safety rules, field classification rules, loading rules, logging rules, and submission rules.

The shared personal profile contains identity, contact details, address, employment, housing, and generic form facts using the `bitwarden-personal-profile` schema. Domain files contain only job-specific extensions: citizenship/work authorization policy, salary policy, location preferences, work-mode preferences, document paths, reusable job answers, default field policies, and submission mode preferences.

## Browser Backends

For jobs, prefer permitted direct employer or ATS routes. Accept manually supplied links or authorized official feeds. Never automate LinkedIn discovery, URL collection, outbound clicks, Easy Apply, Notes or tracking. Hand off LinkedIn-only applications manually and prevent duplicate attempts. Check the private `applicationChannel` before opening a posting. For LinkedIn use the [manual handoff](references/parallel-applications.md) only. Prepare approved answers and CV for the user without automated platform activity or a duplicate external attempt.

Use available browser automation in this order:

1. Native Codex browser/computer-control if available.
2. `agent-browser` CLI.
3. Playwright MCP.
4. Browser harness fallback.

Never use CAPTCHA-solving services, stealth browser patches, proxy rotation, fake identities, account evasion, or automated bypass of MFA/login walls.

## Application Modes

The private field policy may define:

- `inventory_only`: inspect fields and log required actions. Do not fill or submit.
- `assisted_review`: fill safe known fields. Stop before submit and ask the user.
- `auto_submit_when_fully_answerable`: submit only when every condition below passes.
- `never_submit`: never submit, even if all fields are known.

Default to assisted review unless private policy enables autonomous submission.

For a standing policy, autonomous submission requires explicit user authorization and `submission.autoSubmitAllowed: true`. It is allowed only when `submission.defaultMode` is `auto_submit_when_fully_answerable` and all required fields, documents, filters, and blocker checks pass.

An explicit one-run instruction naming the exact postings and delegating submission to individual workers may supersede assisted review for those postings only. Bind the explicit time-limited grant to the exact scope digest and private revision. Revocation or any change stops further actions. Do not edit the private defaults. Preserve every other restriction, including field permissions, site rules, eligibility and uncertainty locks. Without that specific grant use the standing policy.

Filling and submitting are separate permissions. In assisted review, apply authorized known answers without asking again. Never interpret permission to fill as permission to submit.

## Auto-Submit Requirements

The agent may submit only if all conditions are true:

- the role passes user-defined filters
- all required fields are answered by validated policy
- all required uploads are available
- no CAPTCHA, MFA, login, or account-creation blocker appears
- no unknown required custom question appears
- no legal, export-control, nationality, or eligibility edge case appears
- no field conflicts with the user's private policy
- the current site does not prohibit the intended automation mode according to available instructions or terms surfaced during the flow

## New-account safeguards

Preparation workers never register, sign in or handle credentials. Park the job for the coordinator. Respect `stopOnLoginCreation` by stopping before creation and requiring separate, explicit authorization for that portal. Permission to prepare or submit does not imply registration permission.

Only the assigned application owner may proceed when registration is mandatory, the portal permits it, no existing account or pending attempt is indicated, and the user has authorized this new account. Serialize access across the entire portal, including related login domains. Recheck account state after taking ownership. Stop for uncertainty, existing accounts, CAPTCHA, MFA, email verification or an unavailable secure input path. Never attempt account recovery or create another account automatically.

Use a fresh cryptographically random password for each authorized registration, generated inside a trusted transient secret-input operation that meets the portal rules. Keep it only in memory through confirmation. Disable password saving, traces, recordings and screenshots. Never expose it to prompts, command arguments, clipboard, logs, files, reports or the ledger. Discard it immediately. If these conditions cannot be guaranteed, hand off to the user. Registration never grants application submission rights.

## Hard Stops

Stop the affected application and ask the user if any of these occur. In a batch, park its draft and continue independent jobs unless the blocker affects them too.

- CAPTCHA
- MFA
- login required and no active session exists
- required registration without the [new-account safeguards](#new-account-safeguards), or an existing or ambiguous account during registration
- payment or billing
- unclear legal question
- export-control or defense nationality restriction
- request to certify something not represented in private policy
- unknown required question at submission or when the next step depends on it
- missing required document
- upload failure
- page error
- field ambiguity that changes legal, compensation, or eligibility meaning
- browser automation would need stealth, proxy, CAPTCHA solving, or terms evasion
- policy conflict

For motivation questions, follow [Company-Specific Motivation](#company-specific-motivation) before treating a missing answer as a blocker. A draft cannot authorize submission.

## Required field checks

In assisted review, leave unresolved answers blank and finish every independent permitted field and upload on the accessible page. Group remaining questions for review. A missing required answer blocks submission. Never guess or bypass a required control.

Apply these checks on every step, after conditional fields appear and before handoff.

1. Inventory all visible and enabled controls, including grouped choices, uploads and custom selectors. Check labels, accessible names, required attributes, asterisks, help text and validation errors. Include prefilled and imported answers.
2. Resolve against current policy using aliases across languages and portals. Normalize case, punctuation and spacing. Read the entire question, including negation, destination, timeframe and available choices. Prefer explicit scoped mappings over generic aliases. Treat false and zero as real answers.
3. In a permitted filling mode, apply each unambiguous authorized match without a repeat question. Check that the selected option expresses the intended answer. Preserve conflicting user edits for review. A missing alias alone does not make a clear semantic match unknown.
4. Re-read displayed values and errors after changes. Repeat for newly revealed fields until stable. Never submit to discover errors. Account for each required field as verified, unresolved or blocked. Flag unresolved labels with their options and the exact missing decision together. Distinguish technical failures from missing facts. Do not mark the application ready with any required gap.

## Field Handling Policy

Classify every field as one of:

- `safe_known`: can be filled from profile without asking if policy permits.
- `sensitive_known`: can be filled if explicit policy exists, but must be logged carefully.
- `strategic_known`: can be filled if policy exists.
- `unknown_required`: required and not answerable from policy; stop.
- `unknown_optional`: optional and not answerable from policy; skip unless policy says otherwise.
- `custom_question`: company-specific or long-form question.
- `voluntary_disclosure`: demographic or optional disclosure.
- `document_upload`: upload field; use the manifest.
- `legal_edge_case`: unclear or out-of-scope legal meaning; stop.
- `blocker`: prevents completion.

Examples of `safe_known`: name, email, phone, address, generic employment facts, and other fields present in the shared personal profile if policy permits.

Examples of `sensitive_known`: gender, disability, veteran/military status, nationality, citizenship, and demographic survey answers.

Examples of `strategic_known`: salary expectation, relocation willingness, work mode preference, travel willingness, start date, notice period, work authorization, and visa sponsorship.

Use reusable answers only if the private policy explicitly maps the question or permits generic answers.

## Company-Specific Motivation

Treat motivation questions and cover-letter uploads as one requirement when the form offers alternative ways to satisfy it. Apply the private `why_this_company` policy before generic document matching or unknown-question handling.

1. Skip optional text and uploads entirely, even if a letter is available. If requiredness is unclear, inspect the field group and validation instructions before drafting. Never submit to test it.
2. When mandatory and the strategy is `draft_if_required`, automatically draft for review. Prefer short text if accepted. Draft a letter only when necessary. Use the specified language, then the question or listing language. Observe character, word and format constraints.
3. Rank actual must-haves first and nice-to-haves second. Use [motivation.py](scripts/motivation.py) from this skill directory with distinct normalized tags in priority order. The helper uses the verified private revision and returns matching project keys per tag. Map synonyms to tags, including across languages. Read matched actions, limits and anchors in the private index. Revisit only relevant sources for stale, missing or conflicting claims. A tag match alone proves nothing.
4. Follow the private opening guidance. Pair each chosen requirement with a specific supported personal action or result. Never present an advert example, adjacent technology, proposed work or aggregate team outcome as personal experience. If there is no supported fit, flag the gap instead of inventing a draft.
5. Where space permits, use a short opening paragraph, blank lines, clear sections and plain-text bullets pairing each requirement with its evidence. For tight or single-line fields use the strongest match in one concise line. Count the final text including bullets, spaces and line breaks. Shorten by dropping lower-priority points first. Verify the portal’s own counting convention when available.
6. Keep review labels, evidence links and unresolved claims separate from the proposed wording. Respect all fill, upload and submission restrictions. Never treat a generated draft as confirmed motivation or a reusable answer.

Run these examples with the actual field mode, evidence tags and limit. For measurement, pipe only the exact proposed text on standard input. Add `--single-line` for one-line controls.

```sh
uv run --script scripts/motivation.py required "data analysis" "testing"
uv run --script scripts/motivation.py measure --limit 500
```

## Policy-Specific Decisions

Do not decide salary, location, relocation, work authorization, visa, notice period, or start date inside the skill. Load the private policy.

**Salary expectations.** Match by meaning even when the label differs from a saved alias. Apply these rules.

- **Scope.** For `gross_annual`, use one expectation for base salary, generic pay, total compensation, bonus-inclusive pay and OTE. Include optional fields when permitted. Respect narrower base-only policies, explicit units and currency.
- **Exclusions.** Never use expectations as current pay, salary history or a standalone bonus.
- **Format.** Use `rangeMin` and `rangeMax` for a range and `value` for one amount.
- **Unmapped labels.** If the automated owner cannot map a salary label, continue in assisted review in the same tab before any submission attempt.

For work authorization and visa questions, answer only for countries explicitly covered by private policy. Do not infer unsupported countries.

If exact contractual notice period is unknown, do not invent one. Use the policy's conservative answer if available. If a form requires an exact date and policy cannot compute it, stop.

## Document Upload Policy

Use the document manifest. Never hardcode document filenames or paths.

For each upload field:

1. Read label and accepted file types.
2. Match label against manifest rules.
3. Upload only the matching document.
4. Stop if no confident match exists.
5. Stop if the requested file is missing.
6. Do not upload extra documents by default.

Supported document roles: `resume`, `degree`, `transcript`, `references`, `supportingBundle`, `coverLetter`, `portfolioPdf`, and `other`.

## Field Inventory Output

For every application, write a field inventory:

```yaml
applicationUrl:
platform:
roleTitle:
company:
fieldInventory:
  - label:
    type:
    required:
    options:
    currentValue:
    fieldClass:
    matchedProfileKey:
    action:
    confidence:
    verificationStatus:
    unresolvedReason:
documentsRequested:
blockers:
submissionMode:
finalStatus:
```

## Durable learning

Pause affected workers before applying a reusable correction. Trace the decision through the private policy, skill instructions and executable mappings.

**Scope.** Apply these steps even outside an active application.

Observe these safeguards throughout the process.

- Honor temporary instructions without saving them.
- Save authorized reusable facts immediately without asking again.
- Never use a real form to test learning.

Follow these steps before resuming work.

1. **Verify the source.** Run the private source check first. Inspect existing values, references, aliases and competing defaults. Use the private repository workflow and verify private visibility before pushing. If blocked, report the unsaved change without creating a fallback cache.
2. **Update private data.** Choose the destination by the kind of information.

   | Destination | What belongs there |
   | --- | --- |
   | Shared profile | Facts used across domains |
   | Application profile | Job application facts |
   | Field policy | Routing, preferences and answer permissions |
   | Document manifest | Document references |

   Reuse existing keys and references across portals. Record confirmation date and scope. Restrict employer-specific answers to that employer and relevant question.
3. **Correct the workflow.** Fix conflicting skill instructions, executable mappings and private defaults at their canonical sources. Preserve unrelated facts and narrower exceptions. Never persist guesses, secrets, credentials, temporary decisions or one-off consent. Do not infer broader disclosure, filling or submission authority.
4. **Test locally.** Validate YAML and reference resolution. Test the original question, an equivalent alias and a negative or out-of-scope case.
5. **Verify installation.** After landing, refresh the installed skill if changed. Run `scripts/check_context.py` in a fresh process. Verify the returned revision and resolve the corrected answer from the returned paths without conversation context. Resume affected workers only after verification. Report any propagation gap.

## Logging

Status tracking reconciles the private queue and appends one JSON object per application to the application log. Workers return outcomes without editing the shared log.

```json
{
  "timestamp": "",
  "applicationUrl": "",
  "company": "",
  "roleTitle": "",
  "platform": "",
  "mode": "",
  "status": "",
  "fieldsFilled": [],
  "fieldsSkipped": [],
  "unknownRequiredFields": [],
  "customQuestions": [],
  "documentsUploaded": [],
  "blockers": [],
  "submitted": false,
  "notes": ""
}
```

Do not log full sensitive answers unless private policy explicitly allows it.

## Application Workflow

1. Run the private source check above and stop on failure.
2. Load profile, document manifest, and field policy.
3. Validate all files.
4. Run [Job selection](#job-selection) on the listing. Open one application URL only when eligible.
5. Identify platform.
6. Begin [required field checks](#required-field-checks) and inventory all controls.
7. Classify fields and route [Company-Specific Motivation](#company-specific-motivation) before generic answers or uploads.
8. Recheck eligibility if the form reveals additional requirements. Stop on any new exclusion or unresolved eligibility.
9. Fill all fields permitted by policy.
10. Upload matching documents.
11. Skip unknown optional fields.
12. Repeat [required field checks](#required-field-checks). Stop on unresolved requirements.
13. If mode is assisted review, stop before submit.
14. If autonomous submission is authorized and all conditions pass, only the exclusive application owner may submit. Follow the [submission protocol](references/parallel-applications.md#state-changes-and-recovery) for queued jobs.
15. Log outcome.
16. Verify any [durable learning](#durable-learning) triggered during the workflow.

## Output

Return application URL, platform, company and role if known, mode used, fields filled, fields skipped, unknown required fields, custom questions, documents uploaded, blockers, submitted yes/no, log path, and next action.
