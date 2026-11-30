# Phase 1C implementation record

Baseline `75dbbb65c205bb1e36cf270234e9ca0d2b717cae` (merged PR #13), containing accepted Phase 1B head ba5ed86. Branch codex/phase-1c-steam-engine; initially clean tree, same checkout, no worktree/clone/relocation. Maintainer explicitly accepted 1B and authorized 1C implementation/synthetic verification only (2026-11-29 Eastern). No live data requests, real credentials/accounts, deployment/LAN exposure or Phase 2A authorization.

Reviewed required authority/specification/security/architecture/roadmap/decisions, historical evidence, prior implementation records, database/development docs, source/tests/lock/CI. Official documentation retrieval only is permitted. No conflict beyond superseding the prior 1B-only implementation gate. Risks: legacy field freshness uncertainty, safe untrusted parsing and diagnostics, atomic metadata/library/job commits, revocation/lease fencing, scope-sensitive absence and retry coordination.

Plan: immutable-v1 additive v2 schema/provenance; bounded Steam contracts/parser and injectable HTTP transport with live gate unfulfilled; atomic snapshot persistence and versioned manual CSV/JSON preview/commit; SQLite single-flight jobs, lease fencing, persisted retries/schedules/health under explicit user principal; synthetic regressions/upgrade/crash/race tests; full local processing measurements; matrix/build/security/diff checks, logical commits, PR and final hosted inspection. Partial LIB-01/OPS-01/02/CLI-01/SEC-04–08/NFR-01–04/06; full security and live application provider qualification remain later gates.

## Tested foundation checkpoint

Implemented bounded official Steam owned/recent contracts, redacted outcomes and fake-only dispatch, gated TLS construction, v2 evidence/snapshot/job schema, atomic persistence, CSV/JSON parser/preview/commit, CLI and isolated exercise, persistent single-flight claims/expiry fencing, retries/throttle/cadences/health. v1 checksum matches frozen released fixture. Existing trusted repository writes use evidence helpers. No authentication/UI/deployment/live provider work. HTTPX2 2.16.2 promoted from dev to runtime; all package versions remain unchanged. CI adds package build and guarded synthetic exercise only.

Executed uv sync --locked, Ruff format/check, strict mypy and synthetic pytest iteratively. Initial regression run: 4 failures/109 passes from schema-version assumptions in test-only migrations and equal-time zero updates. Updated test-only versions relative to current schema; zero-update regression now supplies genuinely newer evidence under the conflict policy. All original regression coverage retained. Subsequent totals 113, 205, 212, 214 and **217 passed** on CPython 3.14.10; no skips. Ruff lint/format and mypy pass (17 source files). Actual worker-kill/expiry recovery is distinct from exception rollback tests. Added inherited subprocess network guard.

Offline scan initially flagged frozen v1's public checksum. Exact SHA-1 detector identity (not a security hash) is derived from the immutable public migration checksum; only that finding in that fixture is excepted, other fields remain scanned. Initial SHA-256 identity matching did not suppress it; corrected to detector's documented identity representation. Offline scan then passed across 67 source files. No real credential finding or provider request. Private fake request exceptions are sanitized; tests inspect redacted repr/log output.

Risks/policies/limits recorded in STEAM-ENGINE.md, DATABASE.md, MANUAL-IMPORT.md and D-015. Remaining live questions: visibility/empty semantics, entitlements/free flags, precise timestamp units/sentinels and counter overlap; actual application transport/terms/privacy/credentials qualification remains separately authorized. No private raw response/body/IDs in evidence.

## Full local processing measurement

Command: uv run --no-sync python -m tests.measure_engine. Linux x86_64, shared multicore CPU (20 reported logical processors), 31 GiB reported RAM, CPython 3.14.10, SQLite 3.54.1; temporary local test storage, no production-disk claim. Baseline RSS 34.68 MiB, combined peak 65.84 MiB. Deterministic invented 5k/10k games, two assigned profiles with overlapping shared AppIDs and distinct playtime, notes, nullable and zero metrics. Initial timing starts before job submission and includes claim, fake HTTP response, bounded parse/validation, normalization, revalidation and atomic snapshot/job persistence. External calls/enrichment excluded (none executed). Dataset construction occurs before import timing. Parser and normalization timings instrument the actual adapter path; atomic commit includes its revalidation. Manual parser/commit measured separately. 100 independent concurrent reads observe only pre/post counts; 30 warm 50-row pages measured. No wall-clock CI assertions.

| Games/profile | Ownership rows | Initial full path s | JSON parse/validate s | Normalize s | Atomic provider commit s | Repeat sync s | Manual parse s | Manual commit s | Warm page p95 ms | Concurrent read p95 ms |
|---|---|---|---|---|---|---|---|---|---|---|
| 5,000 | 10,000 | 0.3522 | 0.0326 | 0.0575 | 0.2562 | 0.3227 | 0.0625 | 0.1504 | 0.509 | 1.189 |
| 10,000 | 20,000 | 0.6638 | 0.0677 | 0.1158 | 0.4723 | 0.6534 | 0.1308 | 0.3025 | 0.498 | 1.963 |

Synthetic 10k full local import is below 60s and core peak RSS below 512 MiB in this recorded environment. Counts, no duplicate shared games, note/profile isolation, transactional reads and FK integrity asserted. Full dashboard timing and ProtonDB budgets remain later gates. These measurements do not qualify live Steam integration.

Next action: preserve this tested checkpoint, then clean noneditable Python 3.12/3.13/3.14 matrix, package/installed CLI checks, audit/scan/full diff review, final documentation and PR/hosted inspection. HOLD until final required local and hosted checks pass.

## Final local verification checkpoint

Preserved the tested foundation in commit d9c3e567bd923c055909be84d04404cbb69cd5cd through the connected GitHub Git object/ref APIs; published tree 1eeb7349e6cc36518348270a6734a773e711e070 matched the reviewed local index exactly. Same local branch fast-forwarded without rewriting history. This uses the established publishing fallback after direct Git push authentication was unavailable in earlier phases.

Clean noneditable installs succeeded via `UV_PROJECT_ENVIRONMENT=<temporary environment> uv sync --locked --no-editable --python <version>`. Initial full matrix: 217 passed each on CPython 3.12.16/3.13.18/3.14.10, Ruff lint/format and mypy passed each; version and guarded isolated CLI exercise passed each. Final review added cancellation/invalid-budget classification, actual v2-backfill failure rollback and explicit overlapping-profile scale checks. Reinstalled the current project with `--reinstall-package steamcompass` to avoid wheel-cache ambiguity. **Final suite: 218 passed, no skips, on each supported Python version**; Ruff check/format and strict mypy passed on each (17 application source files). Runtime-only clean install with `--no-dev` also passed its guarded CLI exercise.

`uv build` built current sdist/wheel; `uv lock --check` passed. Full-lock export and `pip-audit --disable-pip --no-deps -r <temporary export>` found no known vulnerabilities, no suppressions. `python tools/check_secrets.py` passed across 69 source files; only reviewed exact public-checksum/explicit synthetic-fixture exceptions. No dependency version changes: HTTPX2 promotion changes the project dependency groups only. No runtime/database artifacts tracked. Further local checks will verify installed operation outside the checkout and complete diff/scope review before the final PR.

| Acceptance | Authorized 1C disposition / remaining gate |
|---|---|
| LIB-01 | Synthetic owned/recent contracts, validation/classification, versioned CSV/JSON preview/commit, idempotence and conservative reconciliation implemented/tested; real application/provider semantics remain gated. |
| OPS-01 | Persistent single-flight jobs, fenced claims/expiry recovery, explicit principals, retries/throttle/schedules/health tested; no unattended real-provider service. |
| OPS-02 | Immutable v1/additive v2, uncertain backfill and atomic snapshot/job writes/rollback tested; production backup/restore/upgrade qualification deferred. |
| CLI-01 | Genuine import preview/explicit commit and redacted sync status/inspection/recovery/tick/isolated exercise; authentication/recovery/backup commands later. |
| SEC-04/05 | Persisted scope/role/consent rechecks and synthetic credential gates, no key storage/arguments/discovery; real auth/session/credential lifecycle deferred. |
| SEC-06 | Fixed HTTPS/methods, deadlines/size/parser bounds, redirects rejected, gated TLS settings checked with fake backend; actual ingress/browser/live transport qualification deferred. |
| SEC-07 | Locked install, immutable hosted action pins, build/lint/type/tests/scan/audit preserved; container/release qualification later. |
| SEC-08 | Exact consent before requests/retries/commit and discard on revocation; no raw bodies or profile data in diagnostics. Full notice/retention/export/delete workflows later. |
| NFR-01 | 5k/10k full processing, overlapping profiles/independent metrics, exact counts/notes/isolation and bounded indexed reads tested. |
| NFR-02 local import | Recorded full 10k local path 0.6638s <60s; dashboard timing not claimed. |
| NFR-03 core | Recorded baseline 34.68 MiB/peak 65.84 MiB <512 MiB; ProtonDB memory and production deployment budgets not claimed. |
| NFR-04 | Synthetic malformed/timeout/rate/auth/partial/transaction/claim/revocation failures and actual worker-kill expiry recovery; power loss/disk full/production restore remain later. |
| NFR-06 | Fake transports plus parent/subprocess network guards, redaction/secret checks and synthetic public artifacts; full SEC suite remains partial. |
| Phase 1C exit | Authorized implementation, local synthetic evidence and hosted implementation checks passed; final handoff-head inspection required. |

Next action: finish review, commit final regressions/evidence, open reviewable PR and inspect hosted CI at its final head. HOLD until hosted verification completes. No architecture/scope deviation; live provider gates and all Phase 2A/deployment work remain unresolved and unauthorized.

Final diff/scope review completed against 75dbbb6: v1 checksum/frozen fixture matched; historical provider and prior phase evidence, MIT license and branding unchanged. Original regression intent retained with schema-relative test versions. No tracked databases/secrets/logs/runtime artifacts. Installed runtime-only package also completed its synthetic exercise outside the checkout. `git diff --check` passed. No known synthetic-scope blocker remains except pending hosted verification; all live/production gates remain explicit.

## Hosted verification and handoff

Final reviewed implementation/regressions committed as f8a6ee243c5836d3c28ce64858950198ee281dd3; [PR #14](https://github.com/zach-gh/steamcompass/pull/14) is open and unmerged. Published tree ffc047653d7ab8b05bc98a4c0197f2ff224adb79 exactly matched the local index; local branch synchronized cleanly.

[Hosted run 46349191242](https://github.com/zach-gh/steamcompass/actions/runs/46349191242) passed on f8a6ee2. Inspected all three job step summaries: Python 3.12/3.13/3.14 passed clean locked/noneditable install, Ruff lint/format, strict mypy, package build, pytest, guarded synthetic CLI exercise, version/example-config checks and offline scan. Full-lock dependency audit passed on 3.14; intentionally skipped on the other two to avoid redundant database traffic. No final local test skips. The current evidence-only commit reruns hosted checks; inspect its final head before acceptance.

**PASS recommendation for the authorized synthetic Phase 1C implementation scope, subject to maintainer review and final-head hosted success.** No remaining known synthetic-scope blocker or architecture/scope deviation. This is not production/live Steam qualification. Live application terms/credentials/privacy/visibility/field-semantics/transport acceptance, full authentication/security, production backup/restore/deployment and Phase 2A remain separately gated. No real keys/accounts/library data or live data-endpoint calls, service installation, LAN/public exposure or host infrastructure changes. No private/runtime artifacts tracked.

Exact next action: maintainer reviews PR #14 and latest green checks, decides whether to merge, and separately authorizes any further work. Do not merge automatically. Stop after Phase 1C; do not begin Phase 2A or live account/provider/deployment work. Continue using the same project folder in future authorized phases.
