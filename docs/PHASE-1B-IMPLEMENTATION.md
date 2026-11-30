# Phase 1B implementation record

Baseline: `a9bef02107708c9dc4a1ef958ffb364dbbc118a2` (merged PR #12); verified origin/main contains accepted Phase 1A final commit `9717e95`. Branch: `codex/phase-1b-database`. Initially clean tree. Same project folder, no clone/worktree/relocation. Maintainer explicitly accepted Phase 1A and authorized Phase 1B only (2026-11-29 US Eastern). Phase 1C, real accounts/providers/credentials and deployment remain separately gated.

Reviewed required authority, architecture, security, provider evidence, Phase 1A evidence/workflow, implementation/tests, lock and CI. No scope conflict: this task supersedes the prior Phase 1A-only authorization only for 1B. Consequential choices: sqlite3, explicit transactions, rollback journals/FULL durability, bounded busy timeout, thread-owned short-lived connections, one SQLite writer, migration ledger with immutable statement checksums and catalog validation. No new dependencies or speculative feature tables. Schema work must retain independent nullable Steam fields without claiming qualified provider semantics. Authentication is deferred; actor minting remains trusted internal code only.

Plan: database lifecycle/config/CLI; single initial migration and typed identities; host operations and centralized actor/profile scope/consent checks; synthetic integrity/concurrency/upgrade tests and 5k/10k generators; local matrix/security checks and measurements; diff review, logical commits, PR and final hosted checks. Map to partial LIB-01, OPS-01/02, SEC-04/05/07, NFR-01/04/06, CLI-01 and 1B exit. Full product/security/backup/performance acceptance is not implied.

## Implementation checkpoint

Implemented Database lifecycle and migration ledger/catalog validation, v1 schema (eight tables including history), typed records, trusted host provisioning and centralized actor/profile repositories. Config supports explicit non-secret database path/XDG data default. CLI has db init/migrate/status and redacted parser errors. Added schema/transaction/security/developer docs and D-014. Dependencies, lock and hosted workflow unchanged. No web/loopback behavior change. Original 35 tests retained.

Executed `uv sync --locked` (same 57-package lock), `ruff format`, `ruff check .`, `mypy` and `uv run --no-sync pytest`. Initial suite: 103 passed on CPython 3.14.10. Expanded suite initially reported 1 failed/106 passed: altered migration sequence incorrectly classified unavailable instead of invalid; corrected error translation and verified 107 passed. Additional schema/regular-file hardening produced **110 passed** on 3.14.10. Tests use real temporary files, injected mid-migration DDL/data failure, independent connections/threads, scoped counts/writes, concurrent init/migration, revocation ordering, and actual killed-subprocess ordinary write. No claim of power-loss/disk-full/interrupted-migration qualification. Mypy passes 9 application source files. Ruff lint/format passes.

Offline source scan flagged a deliberately synthetic unsupported API-key field in a config-rejection fixture. Reviewed and narrowly allowlisted that fixture line; no actual credential. Offline scan then passed across 46 source files; no findings. Initial expected catalog matching was hardened to exclude only SQLite's reserved sqlite_ prefix (not similarly named user objects); added regression and reject nonregular files without blocking. No provider/host service operations.

## Database-only measurement

Executed `uv run --no-sync python -m tests.measure_database` on Linux x86_64, CPython 3.14.10, SQLite 3.54.1, temporary local test files. One fresh database per size; 3 synthetic profiles, 2 standard users plus admin, overlapping two-profile libraries, independent nullable/zero counters, explicit assignments and grant/revocation states, local annotation preserved. Timed shared-game batch, two ownership batches, repeat-all idempotent writes, then 30 warm keyset page queries (50 rows, each including connection/schema/authorization checks). Exact counts, note isolation, FK integrity and indexed query plan asserted; no wall-clock CI assertions. This shared test environment and temporary storage do not represent production hardware/disk durability.

| Shared games | Ownership rows | Shared write s | Two-profile write s | Repeat-all s | Query p50 ms | Query p95 ms |
|---|---|---|---|---|---|---|
| 5,000 | 10,000 | 0.0127 | 0.0532 | 0.0662 | 0.364 | 0.377 |
| 10,000 | 20,000 | 0.0248 | 0.1045 | 0.1327 | 0.365 | 0.379 |

Indexed query confirmed in both cases; combined peak process RSS 34.59 MiB. These are Phase 1B database observations only, not Phase 1C import, dashboard response budgets or final large-library acceptance.

## Acceptance mapping and remaining work

| ID | Phase 1B scope / remaining gate |
|---|---|
| LIB-01 partial | Validated shared AppIDs, independent decimal Steam profiles, nullable platform/recent/raw last-played data, profile ownership keys and idempotent updates; providers/manual import/reconciliation deferred to 1C. |
| OPS-01 partial | Database state and contention categories only; scheduling/jobs/providers deferred. |
| OPS-02 partial | SQLite lifecycle, constraints, transactional migration/history/rollback; full backup/restore and production upgrade qualification deferred. |
| SEC-04 partial | Internal persisted-role and assignment checks on scoped reads/counts/writes with revocation ordering; real authentication, web/HTMX/session boundaries deferred. |
| SEC-05 partial | No secrets in TOML/SQLite/arguments, presence-only fake credential protocol, consent prerequisites fail closed; protected storage/encryption/key lifecycle deferred. |
| SEC-07 partial | Existing locked dependencies/least-privilege hosted checks preserved; local dependency audit/secret scan and hosted matrix passed. |
| NFR-01 partial | Deterministic 5k/10k generators, exact identities/counts, overlap/isolation/notes, indexed bounded query; full engine/UI scale tests deferred. |
| NFR-04 partial | Failed migration/atomic batch rollback, lock contention, concurrent migration and killed-process ordinary write; provider/disk-full/backup/power-loss cases deferred. |
| NFR-06 partial | Synthetic data, network guard and safe errors; full security suite remains outstanding. |
| CLI-01 partial | Genuine db init/migrate/status, no records/paths/credentials printed, safe argument errors; import/sync/recovery/backup commands deferred. |
| 1B exit | Schema/migrations, internal authorization/consent, safe credential interface and 5k/10k generators implemented; final local and hosted matrices passed. |

## Final local verification and publishing checkpoint

Preserved tested foundation as commit `c9c0deda0a26c9bc53326ba064a32091870fa351` via the connected GitHub Git-object/ref APIs (direct Git push authentication was unavailable in Phase 1A). Published tree `a4a210069e2eb0b7096123497cec1d430438b318` exactly matched the staged local tree. Fetched and fast-forwarded the same local branch; no history rewrite or worktree. No permission rejection or credential acquisition.

Clean noneditable installs: `UV_PROJECT_ENVIRONMENT=<temporary environment> uv sync --locked --no-editable --python <3.12|3.13|3.14>` succeeded. Initial full matrix: 110 passed each, Ruff lint/format and strict mypy passed each. Final review added commit-time lock rollback, read-only status/FK corruption and mutation/usage exit-code tests; final `python -m pytest` result: **113 passed, no skips, on each of CPython 3.12.16, 3.13.18 and 3.14.10**. Ruff check/format and mypy again passed on each (9 application source files). `steamcompass --version` passed each. Installed import and actual db status/init/migrate/status CLI sequence also passed outside the checkout against a disposable synthetic database; status did not create it. No running listener or provider traffic.

`uv build` built sdist/wheel. `uv lock --check` passed. Exported the full unchanged lock with `uv export --locked --no-emit-project --format requirements-txt`, then `pip-audit --disable-pip --no-deps -r <temporary export>`: no known vulnerabilities, no suppressions. All new data synthetic; offline `python tools/check_secrets.py` passed after the narrow fixture allowlist. Review confirmed no dependency/CI changes, original tests retained, branding/license/provider evidence and Phase 1A history preserved. Database/runtime/build artifacts remain ignored and untracked. No architecture/scope deviation or known unresolved integrity issue. See DATABASE.md for limits and future qualification.

Final local regressions/evidence committed as `c53e99a35af600e644c47176620b16ae8b2f793f`; [PR #13](https://github.com/zach-gh/steamcompass/pull/13) opened and local branch synchronized with matching tree `d7835f2c4add73ed7bad77d19ae3e768316ab94a`.

## Hosted verification and handoff

[Hosted run 46341716322](https://github.com/zach-gh/steamcompass/actions/runs/46341716322) on `c53e99a` completed success. Inspected all three job step summaries: Python 3.12/3.13/3.14 each passed clean noneditable installation, Ruff lint/format, strict mypy, pytest, version/example-config CLI checks and offline secret scan. Full locked dependency audit passed on 3.14; intentionally skipped on 3.12/3.13 to avoid redundant vulnerability-database traffic. Final local suite has no skipped tests. This evidence-only handoff update triggers another run; inspect that final head before accepting the PR.

**Recommendation: PASS for Phase 1B foundation, subject to maintainer review and successful final-head hosted checks.** No remaining known Phase 1B blocker or scope deviation. Full functional/security/operations acceptance remains partial as mapped above. Do not interpret synthetic SQLite results as live provider, complete import, dashboard, credential lifecycle, production backup/restore or power-loss qualification. No real account data, provider calls, secret material, host configuration changes or deployment used. Original Phase 1A tests, license/branding and historical provider evidence preserved; no runtime artifacts tracked.

Exact next action: maintainer reviews PR #13 and its latest green hosted checks, then decides whether to merge. Do not merge automatically. Stop after Phase 1B and await review; Phase 1C requires separate explicit authorization. Keep the same local project folder. No scope deviation; SQLite >=3.37 is an explicit runtime prerequisite. Phase 1C remains unauthorized.
