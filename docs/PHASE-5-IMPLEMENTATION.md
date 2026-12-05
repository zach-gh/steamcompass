# Phase 5 — consolidated engineering Checkpoint 1

**Current disposition:** [execution-readiness checkpoint](PHASE-5-EXECUTION-READINESS.md) supersedes current-state claims below. SC-5-01/02/03 and the bounded exact-image eleven-CVE applicability decision are accepted within their specified scope/expiry; narrow E-3/E-6 exceptions accepted, E-1/2/4/5 outstanding. Actual finite tools and offline operational importer are prepared; no actual dispatch/activation/deployment. Earlier proposals and measured evidence below remain historical.

Checkpoint 1 record retained below. The maintainer accepted its foundations for continued development; current focused corrections, exact evidence and outstanding gates are in [the focused continuation](PHASE-5-FOCUSED-CLOSURE.md).

## Authority and disposition

The maintainer authorized Phase 5 after merged PR #18. Baseline `9f3ec86a367e0d14f4cb00d73a04ad06ddfed402` was verified to have the identical tree to reviewed `8cab98d5e278b255bd8b8f3480de7fdfc3f03179`. Work remained in the original checkout on `codex/phase-5-production-release`. D-037 records authority; D-038 records implementation decisions. This document describes the consolidated initial checkpoint for independent review, not deployment or full v1 acceptance.

**Full public v1 release HOLD.** Mandatory actual comparable pricing/history remains unsupported, operational provider/cache and actual installation gates remain closed, and SEC-07 requires independent review/remediation of 47 high OS-package findings (11 unique CVEs). No waiver or conditional release exception is approved. No actual provider/archive request, real credential entry, personal access, correspondence, delivery, ordinary real-cache activation, Mojito inspection/change, deployment, final PR, merge, tag or release occurred.

## Work packages and acceptance

| Package | Acceptance IDs | Implemented checkpoint behavior |
|---|---|---|
|5A Security|SEC-01/02/03/05/06|Explicit protected HTTPS mode, exact origin and immediate proxy, strict forwarding, secure cookies, protected setup/recovery and encrypted credential lifecycle|
|5B Stewardship|SEC-04/08/09, OPS-02, NFR-07|Versioned scoped consent/export, confirmed account/profile purge, retention, consistent snapshots, offline rollback and fail-closed restore review|
|5C Qualification|LIB-01/03/04, META-01, REV-01, COMP-01/03, PRICE-01, WISH-01, ALERT-01|Consolidated current public-source/rights register, finite individual proposals and explicit conditional exceptions proposed only|
|5D Operations|OPS-01, CLI-01|Separate durable maintenance worker; reused existing provider queues behind explicit authored injection, contract/credential/consent/identity/lease/quota fences|
|5E Installation|SEC-07, OPS-02, CLI-01|Pinned non-root image, isolated backend/worker Compose, disposable container upgrade/recovery, private HTTPS templates and prepare-only Mojito/Unraid plan|
|5F Verification|UI-01, NFR-01–07, SEC-01–09|Locked installed matrix, preserved prior cases/contracts, Chromium, resources, dependency/image audits and complete release register|

The [release-readiness register](PHASE-5-RELEASE-READINESS.md) maps every acceptance row and all fourteen original capability targets to evidence and remaining gates. Approved requirements retain their classifications.

## Implemented boundaries

Production must be explicitly configured with a dedicated exact HTTPS hostname/default TLS port, one exact trusted proxy IP and protected storage. Nonloopback binding does not activate production. Uvicorn forwarding trust stays disabled. The application rejects direct backend traffic (apart from minimal loopback health), duplicate/unknown/conflicting forwarding, arbitrary host selection and identity headers. Cookies use Secure/HttpOnly/SameSite=Lax, __Host-, Path=/ and no Domain. HSTS is production-only; existing CSRF, CSP, no-store/no-referrer and narrow opaque-origin same-origin document-navigation proof remain. Demo seeding is refused in production.

Production credential storage extends the existing maintained Fernet/keyring/file-generation design; synthetic Vault behavior remains. No secret readback or secret arguments were added. Activation verifies decryptability and current generations. Local password recovery invalidates sessions and identity authority. Lost-key credential discard is explicit, offline, exclusively locked and confirmed; it never silently replaces a master key. Correct operator-held key recovery and reentry procedures are in the [operations guide](PHASE-5-OPERATIONS.md).

Privacy-v2 records exact operation/profile scope, notice and revisions. Old consent records remain intact on migration but cannot authorize current activation without the current notice. Recent-auth scoped JSON/tall CSV exports are bounded (250,000 rows, 32 MiB output, conservative 128 MiB collection), formula-safe and omit credentials, sessions, other-profile and licensed derivative data. Confirmed administrator account deletion preserves shared profiles; profile purge transactionally removes its private graph and fences late work while preserving unrelated records. Unattributed legacy quarantine values can block purge pending operator reconciliation. Minimal audit retains no deleted content. Retention preserves durable correctness witnesses: 30-day detail/logs, 90-day events.

Backups use SQLite's online API, protected local storage, bounded snapshot deadline/size, capacity checks, integrity/FKs, manifest/checksum and atomic publication. Sessions/tokens are sanitized; master keys and licensed cache are separate. Default daily backup retains 14 daily copies, configurable 1–365; pruning follows verified success and holds during backward clock/future-copy ambiguity. Same-disk copies do not protect against disk loss. Offline exclusive restore snapshots current valid state, stages supported migrations, atomically publishes/rolls back and invalidates sessions, consent, schedules, activations, queued work and old outbox. Maintenance blocks browser access until explicit deletion/consent/credential reconciliation. Daily successful backups imply approximately 24-hour recovery-point exposure, not zero data loss or forensic erasure.

The explicit worker owns persisted maintenance due times/leases/fences; web startup does not start workers. Outages coalesce, expired leases cool down, shutdown is graceful. Default worker runs maintenance only. Library/price orchestration reuses existing queues with explicit synthetic dependency injection and guarded mock dispatch outside write transactions. Actual transports always refuse: credentials/configuration/harness success alone cannot enable them. Reviewed contract revision/expiry/rights/retention, operator authority, credential generation, current notice consent, identity/assignment, epoch, quota and cooldown checks fence dispatch and commit.

## Measured verification

All measurements use authored data and disposable local environments. [Evidence index](phase-5-evidence/README.md) identifies reports and screenshots. Runtime source is frozen at logical commit `7f5eb8c`; later checkpoint documentation does not change application behavior.

| Check | Actual result |
|---|---|
|Fresh locked noneditable CPython 3.12.16 / 3.13.18 / 3.14.10|**1,094 passed, zero skipped each**; 63.477 / 64.788 / 65.086 seconds; 95 installed source/assets equal current source|
|Quality/distribution|Ruff, format (226 files), strict mypy (61 modules), wheel/sdist, installed CLI/config/guarded sync passed; dependencies/lock unchanged|
|Preservation|All 1,025 original cases retained; 56 prior test files, 436 historical evidence files, 14 qualification harnesses unchanged; v1–v19 source prefix and accepted spec tables exact|
|Prior browser flows|Phase 4 normal/demo: 54 screenshots, six flow groups; prior Phase 3: ten flow groups; semantic JS/no-JS and sandbox refusal; zero external requests/errors|
|Protected HTTPS Chromium|36 screenshots across 1440×900, 1280×800, 390×844, JS/no-JS; setup/login/onboarding/consent/export/credentials/confirmation/backup/health; zero external requests/errors|
|TLS trust|Ephemeral local certificate, valid chain/hostname accepted and wrong hostname refused; process-only Chromium SPKI/resolver configuration, no global trust/DNS changes|
|Installed demo lifecycle|Hidden-input PTY startup/shutdown on all three versions, distinct loopback ports, exit zero, cleanup/no traceback|
|Prior HTTP/ranking/picker|68 cases ×30 warm requests, nearest-rank p95 maximum 79.27 ms; concurrency and alert evaluation recorded separately|
|New affected HTTP|20 cases ×30 warm requests, two users/overlapping 5k/10k profiles; maximum p95 89.96 ms, peak 102.07 MiB|
|10k core import|0.8001 seconds, 66.99 MiB peak; separate full 10k semantic rank cold 210.21 ms / warm p95 226.52 ms|
|10k snapshot/recovery|Backup 0.0506 seconds; isolated fresh restore 0.0374 seconds; 3,584,000-byte DB; concurrent browse p95 16.05 ms|
|Disposable container|Clean setup, populated schema19 upgrade/failed migration rollback, worker restart, protected rotation/key recovery, backup/restore/maintenance hold, capacity/publication rollback and repeat restore, graceful exit zero|
|Container overhead|Startup 1.4877 seconds; 5k/10k library p95 8.819/10.761 ms; web peak 94.45 MiB, 512 MiB application bound retained|
|Dependency audit|Locked Python dependency audit: no known vulnerabilities at scan time|
|Image audit|0 critical, 47 high, 62 medium, 74 low, 12 unknown; zero Python-package findings; **SEC-07 HOLD**, no ignores/waivers|

Local unpublished image: `sha256:d4ef05e54ff8173335a3b01a93cf3394b75405cb82488b8c2075cf9c10412093`. Official Python 3.14.10 slim-trixie amd64 base and exact OS fixes are documented in the [image review](PHASE-5-IMAGE-REVIEW.md). Container tests verified nonroot UID, zero capabilities, read-only root, no-new-privileges, seccomp, narrow mounts, PID/memory/CPU/tmpfs limits, network-none and no setuid/setgid files. Test UID was explicitly mapped to the disposable host-owned fixture directory. Scanner tooling used a separate 3 GiB resource budget; application limits were not relaxed. Build inputs are pinned; future repository availability and bit-for-bit image reproducibility are not claimed.

The least-privilege hosted workflow now also runs this branch on push, adds authored HTTPS/container checks and never publishes/deploys images. Exact final commit/run disposition accompanies the checkpoint handoff; local pass results are not substituted for hosted results.

## Failures found and corrected

Fresh same-version installed packages initially reused an old wheel; forced reinstall plus all-95-file equality now verifies each matrix runtime. HTTPS checks exposed premature request URL caching, and privacy rendering exposed a duplicated context name; both were corrected and browser/matrix checks rerun. Actual container fault injection exposed same-inode rollback leaving a second hardlink when publication failed; cleanup now removes that link and repeat restore is tested. Invalid overlong hostnames and backward-clock backup retention were corrected. A broad build context was narrowed to wheel/requirements/Dockerfile.

Automatic approval review rejected a proposed upgrade migration that broadly revoked nonlocal consent/deleted schedules. That command was not executed. The implemented alternative preserves records and requires current-notice consent at activation. No approval remains pending for that rejected command.

Initial image-scanner attempts exhausted a 256 MiB tmpfs and then a 1 GiB scanner budget; a separate protected workspace/3 GiB scanner completed. These failed attempts are not passing application evidence. High findings remain visible for independent review rather than being suppressed.

## Unexecuted gates and next sequence

No actual host/provider/client qualification was attempted. Real Mojito/Unraid storage, ingress/DNS/certificates/IPv4/IPv6, real operator recovery, physical outage/power-loss, physical handheld/other browser engines and formal accessibility certification remain unverified. Local timings are not production-host/provider performance. External consumed ledgers were not accessed, modified or renewed.

1. Independently review this exact checkpoint, especially proxy/consent/deletion/recovery boundaries and the [image findings](PHASE-5-IMAGE-REVIEW.md); require focused corrections before security acceptance.
2. Resolve mandatory pricing permission/edition/history/retention/quota evidence and review each proposed conditional exception independently. Keep full v1 HOLD where mandatory evidence is absent.
3. Review the separate finite S-1/R-1/P-1/A-1/C-1/N-1 proposals in the [provider register](PHASE-5-PROVIDER-QUALIFICATION.md). None is approved or executed by this handoff.
4. Separately approve the exact bounded read-only inspection in the [Mojito plan](PHASE-5-MOJITO-DEPLOYMENT.md), if desired; then only after applicable gates, consider a concrete finite private deployment/client exercise.
5. Stop at Checkpoint 1 for independent review. Anticipated PR #19 belongs to the later final checkpoint; merge/tag/publication require separate approval.
