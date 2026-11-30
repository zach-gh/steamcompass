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
