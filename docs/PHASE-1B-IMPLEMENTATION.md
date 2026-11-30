# Phase 1B implementation record

Baseline: `a9bef02107708c9dc4a1ef958ffb364dbbc118a2` (merged PR #12); verified origin/main contains accepted Phase 1A final commit `9717e95`. Branch: `codex/phase-1b-database`. Initially clean tree. Same project folder, no clone/worktree/relocation. Maintainer explicitly accepted Phase 1A and authorized Phase 1B only (2026-11-29 US Eastern). Phase 1C, real accounts/providers/credentials and deployment remain separately gated.

Reviewed required authority, architecture, security, provider evidence, Phase 1A evidence/workflow, implementation/tests, lock and CI. No scope conflict: this task supersedes the prior Phase 1A-only authorization only for 1B. Consequential choices: sqlite3, explicit transactions, rollback journals/FULL durability, bounded busy timeout, thread-owned short-lived connections, one SQLite writer, migration ledger with immutable statement checksums and catalog validation. No new dependencies or speculative feature tables. Schema work must retain independent nullable Steam fields without claiming qualified provider semantics. Authentication is deferred; actor minting remains trusted internal code only.

Plan: database lifecycle/config/CLI; single initial migration and typed identities; host operations and centralized actor/profile scope/consent checks; synthetic integrity/concurrency/upgrade tests and 5k/10k generators; local matrix/security checks and measurements; diff review, logical commits, PR and final hosted checks. Map to partial LIB-01, OPS-01/02, SEC-04/05/07, NFR-01/04/06, CLI-01 and 1B exit. Full product/security/backup/performance acceptance is not implied.

## Implementation checkpoint

Implemented Database lifecycle and migration ledger/catalog validation, v1 schema (eight tables including history), typed records, trusted host provisioning and centralized actor/profile repositories. Config supports explicit non-secret database path/XDG data default. CLI has db init/migrate/status and redacted parser errors. Added schema/transaction/security/developer docs and D-014. Dependencies, lock and hosted workflow unchanged. No web/loopback behavior change. Original 35 tests retained.

Executed `uv sync --locked` (same 57-package lock), `ruff format`, `ruff check .`, `mypy` and `uv run --no-sync pytest`. Initial suite: 103 passed on CPython 3.14.10. Expanded suite initially reported 1 failed/106 passed: altered migration sequence incorrectly classified unavailable instead of invalid; corrected error translation and verified 107 passed. Additional schema/regular-file hardening produced **110 passed** on 3.14.10. Tests use real temporary files, injected mid-migration DDL/data failure, independent connections/threads, scoped counts/writes, concurrent init/migration, revocation ordering, and actual killed-subprocess ordinary write. No claim of power-loss/disk-full/interrupted-migration qualification. Mypy passes 9 application source files. Ruff lint/format passes.

Offline source scan flagged a deliberately synthetic unsupported API-key field in a config-rejection fixture. Reviewed and narrowly allowlisted that fixture line; no actual credential. Final scan pending. Initial expected catalog matching was hardened to exclude only SQLite's reserved sqlite_ prefix (not similarly named user objects); added regression and reject nonregular files without blocking. No provider/host service operations.

## Database-only measurement

Executed `uv run --no-sync python -m tests.measure_database` on Linux x86_64, CPython 3.14.10, SQLite 3.54.1, temporary local test files. One fresh database per size; 3 synthetic profiles, 2 standard users plus admin, overlapping two-profile libraries, independent nullable/zero counters, explicit assignments and grant/revocation states, local annotation preserved. Timed shared-game batch, two ownership batches, repeat-all idempotent writes, then 30 warm keyset page queries (50 rows, each including connection/schema/authorization checks). Exact counts, note isolation, FK integrity and indexed query plan asserted; no wall-clock CI assertions. This shared test environment and temporary storage do not represent production hardware/disk durability.

| Shared games | Ownership rows | Shared write s | Two-profile write s | Repeat-all s | Query p50 ms | Query p95 ms |
|---|---|---|---|---|---|---|
| 5,000 | 10,000 | 0.0126 | 0.0532 | 0.0662 | 0.360 | 0.378 |
| 10,000 | 20,000 | 0.0253 | 0.1046 | 0.1312 | 0.360 | 0.375 |

Indexed query confirmed in both cases; combined peak process RSS 34.75 MiB. These are Phase 1B database observations only, not Phase 1C import, dashboard response budgets or final large-library acceptance.

## Acceptance mapping and remaining work

| ID | Phase 1B scope / remaining gate |
|---|---|
| LIB-01 partial | Validated shared AppIDs, independent decimal Steam profiles, nullable platform/recent/raw last-played data, profile ownership keys and idempotent updates; providers/manual import/reconciliation deferred to 1C. |
| OPS-01 partial | Database state and contention categories only; scheduling/jobs/providers deferred. |
| OPS-02 partial | SQLite lifecycle, constraints, transactional migration/history/rollback; full backup/restore and production upgrade qualification deferred. |
| SEC-04 partial | Internal persisted-role and assignment checks on scoped reads/counts/writes with revocation ordering; real authentication, web/HTMX/session boundaries deferred. |
| SEC-05 partial | No secrets in TOML/SQLite/arguments, presence-only fake credential protocol, consent prerequisites fail closed; protected storage/encryption/key lifecycle deferred. |
| SEC-07 partial | Existing locked dependencies/least-privilege hosted checks preserved; final audit/secret/hosted results pending. |
| NFR-01 partial | Deterministic 5k/10k generators, exact identities/counts, overlap/isolation/notes, indexed bounded query; full engine/UI scale tests deferred. |
| NFR-04 partial | Failed migration/atomic batch rollback, lock contention, concurrent migration and killed-process ordinary write; provider/disk-full/backup/power-loss cases deferred. |
| NFR-06 partial | Synthetic data, network guard and safe errors; full security suite remains outstanding. |
| CLI-01 partial | Genuine db init/migrate/status, no records/paths/credentials printed, safe argument errors; import/sync/recovery/backup commands deferred. |
| 1B exit | Schema/migrations, internal authorization/consent, safe credential interface and 5k/10k generators implemented; final local matrix and hosted verification pending. |

Next action: preserve this tested foundation checkpoint, run clean noneditable installs and full checks on 3.12/3.13/3.14, final source/dependency scans and diff review; open PR and inspect final hosted CI. Recommendation: HOLD until required final verification passes. No scope deviation; SQLite >=3.37 is an explicit runtime prerequisite. Phase 1C remains unauthorized.
