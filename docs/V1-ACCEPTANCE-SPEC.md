# SteamCompass v1.0 — Requirements and Implementation Acceptance Specification

## Current release allocation

**D-066 · private qualification only.** LIB-01, OPS-01 and SEC-06 start with owner-requested operation and a persistent installation-wide maximum of 60 ordinary Steam attempts in any rolling 24 hours, subject to lower limits. Count before dispatch. Neither a quota nor the [finite S-2 procedure](phase-5-beta/attended.md) grants any ordinary access. Keep unattended operation disabled pending separate qualification. Retain public release requirements.

**D-064, accepted 23 December 2026.** Practical v1.0 requires local library management and organization, backlog, personalized recommendations, device-specific assessments and overrides, ordinary authorized Steam library and aggregate review integration, qualified community compatibility (COMP-01/03), material compatibility notifications, manual wishlist management and import, saved targets and alert preferences, multi-user profile isolation, SEC-01–09, backup, restore, recovery, supported Linux and Unraid installation, and the other existing non-pricing obligations.

Move unqualified commercial prices, historical prices and automatic price alerts to provisional v1.1. Retain implementation, tests, evidence and qualification standards including D-010. Where separately permitted and qualified, informational reports must state their source, scope, receipt time, expiry and verification limits. Never let an unverified report alone trigger alerts, purchase recommendations, historical-low claims or verified price ordering. Label local lows with explicit observation periods, comparable scope and gaps. The private ITAD exercise grants no public feature rights. This allocation supersedes contrary pricing dependencies in older phase gates, workflows, matrices and status records. Historical evidence remains unchanged.

[D-065](DECISIONS.md#d-065--single-owner-priority-and-v10-fallbacks-accepted-2026-12-23) prioritizes one private owner, then independent public self-hosting. No household qualification, extra accounts or household deployment exercises are required. Keep multi-profile functionality, synthetic concurrency, isolation and security gates. The [feature freeze](DECISIONS.md#d-064--practical-v10-and-offline-feature-freeze-accepted-2026-12-23) remains in force.

### Approved conditional fallbacks

These approvals supersede earlier open exception decisions for these rows only. Verify each fallback in the release build. Do not count the corresponding provider capability as delivered.

| ID | Accepted v1.0 behavior | Continue when qualified |
| --- | --- | --- |
| E-1 | Use independently qualified factual fields with provenance, unknowns and local placeholders. Missing artwork rights do not block release. | Broader descriptions and metadata, separately licensed artwork with cache and display rights |
| E-2 | Link to the exact Steam game, show unknown official status where no permitted assessment exists, separate personal and community observations. Never infer unsupported. | Authoritative Valve assessment with identity and date |
| E-4 | Manual completion and unknown progress when unreliable. Preserve unsupported, absent, private, unavailable and known zero distinctions. | Best-effort scoped achievement synchronization |
| E-5 | Manual wishlist management and import. Preserve notes, targets and local decisions. | Authorized, sufficiently complete owner feed with conservative reconciliation |

The [qualification and private beta plan](phase-5-beta/README.md) distinguishes access decisions from engineering evidence. E-3, E-6 and N-1 remain unchanged.

## Original baseline and subsequent evidence

Current S-1 results checkpoint: accepted R-1 remains PASS_FINITE_AGGREGATE/spent. Exact approved `752fcd1` S-1 completed two normalized complete responses/zero retries and protected owner comparison; authority permanently spent. Seven additional nonprivileged plus three operator-admin firewall reads completed. See [S-1 results and infrastructure review](PHASE-5-S1-RESULTS.md). Preserve1179 prior cases/v1-v21/locks/contracts/history/security decisions/E-3/E-6. No ongoing personal/provider access, A-1/C-1, activation, host change/deployment, PR/merge/release; full production/security/v1 HOLD.

**Status:** accepted by the maintainer via merged PR #11 (2026-11-29 US Eastern), baseline `fe3fd82a9389666e0f241874a14923742bafa432`. Subsequent phase authorizations and accepted foundations are recorded in DECISIONS.md. Bounded Phase 2B engineering scope does not waive or redefine any mandatory v1 requirement; operational real-data integration, deployment and later phases require separate authorization.

## 1. Authority, intent and release scope

SteamCompass: **Know what you own. Know what runs. Know what to play.** Independent, MIT-licensed, small noncommercial self-hosted Steam library intelligence application, with a polished Linux-first dark gaming UI. Build from scratch; never use Steam Library Matrix as a foundation. Public source, no planned central service or marketing. Portable Docker Compose on Linux and Unraid; multiple Steam profiles from inception. No mandatory paid API, subscription, AI, cloud backend or third-party identity service.

This specification consolidates [requirements](REQUIREMENTS.md), [decisions D-001–D-011](DECISIONS.md), [architecture](ARCHITECTURE.md), [UI design](UI-DESIGN.md), [security](SECURITY-PRIVACY.md) and [provider evidence](PROVIDER-TECHNICAL-VALIDATION.md). The security specification is normative in full; this document does not weaken any of its controls. D-010 governs ITAD. Accepted decisions prevail over older proposals; this accepted specification governs release allocation, measurable acceptance and phase gates. If conflict remains, stop affected work and record resolution rather than silently change a requirement.

- **M (mandatory):** implement and verify for v1.0. Optional setup must not prevent local use. Core features are mandatory even when external providers are disabled; show honest unavailable states.
- **C (conditional integration):** intended v1.0 feature, but external access or data quality remains unqualified. Develop within relevant authorized phase; enable only after provider-specific permission and technical gates pass. If blocked, implement documented useful fallback and obtain explicit maintainer approval of release exception. Not silently dropped or counted as delivered.
- **O (optional configuration):** not required to configure or use the application; when supplied and enabled, the feature must meet its acceptance and gate. Optional ntfy is an intended v1 deliverable, not a prerequisite for local alerts.
- **Later:** outside v1 unless explicit scope change.

All fourteen original capabilities remain product targets across the revised releases. The approved decision to defer further preliminary provider testing until relevant feature development applies; it is not permission for live requests, permission bypass, or implementation outside authorized phases. No commercial usage, centralized pricing service, automatic purchases, Steam account writes, DRM circumvention, mandatory AI, Steam client replacement, benchmark/FPS predictions, or public-internet deployment. Steam Families, non-Steam inventory, duplicate-purchase warnings, local AI/MCP, installation detection and expanded stores are later candidates.

## 2. Users and complete product workflows

Primary user is a Steam player with a large library who wants to discover owned games suitable for a Linux desktop, handheld or streaming session, track personal progress, and monitor selected games for suitable offers. A household can use one installation with explicitly assigned profiles.

A. First start: local operator bootstraps admin securely; read notice; optionally configure Steam key and consenting profile, device profiles and optional qualified ntfy. ITAD configuration is reserved for the separately qualified pricing milestone. Skip all providers; manual import and local features remain available. No silent outbound calls. Synthetic demo isolated.

B. Library: sync or import, see progress and last successful data, browse immediately while enrichment runs. Grid/table, search, sort, filters, game detail; preserve private annotations across refresh. Switch profiles only within authorized scope.

C. Choose a game: select device, mode, available session time (if estimates available), preferences and backlog constraints. See explainable ranking and uncertainty; random choice from eligible pool. Manual device notes and statuses are authoritative personal inputs, not provider facts.

D. Wishlist: manually add/remove tracked AppIDs, optionally import a qualified Steam wishlist, set target currency/price and alert settings. Save targets and alert preferences with an explicit inactive state. When separately qualified, compare matching offers and scoped historical lows and link to the original retailer. No auto purchase. Missing or stale prices never trigger new deals.

E. Operate: observe provider health, control refresh, review in-app alerts, optionally receive generic ntfy messages, export/delete data and restore backup. Admin manages profiles, consent, access, credentials and global settings. Standard user cannot obtain other profiles' records or change destinations/credentials.

## 3. Functional acceptance matrix

Each criterion is required in the designated phase before its exit unless explicitly allocated to a later gate. Synthetic deterministic fixtures by default; live qualification separately authorized. Phase numbers refer to [roadmap](ROADMAP.md).

| ID | Class / phase | Acceptance |
|---|---|---|
| LIB-01 | M / 1 | Official GetOwnedGames and GetRecentlyPlayedGames adapters; SteamID64 as decimal text, validated AppIDs, independent nullable total/platform/recent playtime and last-played fields. Manual versioned CSV/JSON import with preview/validation. Identical reimport produces no duplicates or loss of local data; malformed, partial, hidden, failed and valid empty inputs handled distinctly. No destructive reconciliation without authoritative complete snapshot and explicit policy. |
| LIB-02 | M / 2 | Grid and compact sortable paginated table with equivalent core facts, name search, combinable genre/mode/reviews/playtime/controller/compatibility filters when data exists, deterministic sort with AppID tie-breaker, explicit unknown filter, reset, empty state, game detail and source links. Preserve browse context on back/navigation. |
| META-01 | C / 2 | Permitted store metadata/artwork; verify AppID, app type, locale, regional scope, categories and rights. Distinguish online/local co-op and multiplayer, controller and native Linux support from unknown; never infer missing as false. Art loading fallback, remote-art opt-out, no unlicensed copied assets. |
| REV-01 | M / 2 | Use documented IUserReviewsService/GetAppReviews (not deprecated appreviews); display aggregate score/count, scope and freshness; verify denominator and zero-review behavior; discard individual review records. Anonymous caching/throttling. Missing summary unavailable, zero reviews unrated. Hardware-filtered reviews optional enhancement after separate qualification. |
| COMP-01 | M+C / 2 | Separate Valve Deck/other platform assessment (C), native Linux (C) and locally derived ProtonDB report evidence (M subject to license/full scan gate). Explicit source/date/unknown/stale. Exact published ProtonDB tier (C) only via qualified permitted source; otherwise label local evidence as local, link out, no invented official rating. Unsupported != unavailable. |
| COMP-03 | M / 2,4 | Version-aware community report normalization, relevant OS/GPU/driver/Proton observations and sample size/date/confidence; bounded streaming import with atomic staging and tested license/retention/attribution. Qualitative device suitability only; no FPS or guarantee. Insufficient/obsolete evidence clearly labeled. |
| LIB-03 | C / 2 | Qualify read-only achievement definitions/progress; unlocked/total, percentage and freshness where supported. Test one supported and one unsupported/no-achievement game where possible; missing/private != zero. Incremental/on-demand fetching, no synchronous whole-library scan; manual status fallback. |
| LIB-04 | C / 4 | IGDB preferred optional completion-time integration after terms/auth/source mapping qualification. Show quick/normal/full estimates in useful units, count/confidence/source where available. Unknown or manual estimate if unavailable; no silent title-only matching, no HLTB scraping. |
| COMP-02 | M / 4 | Create/edit personal desktop Linux, handheld and streaming device profiles (OS, CPU/GPU, RAM, optional preferences); distinguish host compatibility from streaming. Profile-scoped device notes/overrides remain separate from facts and override ranking only in applicable context. |
| BACK-01 | M / 4 | Profile-scoped manual statuses (unstarted/in progress/completed/abandoned or equivalent), tags, notes, exclusions, saved searches and statistics. No-playtime != never played, playtime != completion. Preserve local status during all provider sync. |
| REC-01 | M / 4 | Filter eligible games by device, mode, preferences, backlog and available estimates; deterministic explainable component scoring with unknown handling and user overrides; random selection from eligible pool. No excluded games or cross-profile leakage; no recommendation when no candidates. No mandatory AI. |
| WISH-01 | M+C / 3 | Manual wishlist/import, target prices, notes and explicit local membership (M); permitted automatic Steam import (C), verify pagination, privacy, completeness, duplicates, removals and conflicts. Partial/error/filtered result never removes local entries or targets. No Steam wishlist writes. |
| PRICE-01 | Provisional 1.1 / 3 | ITAD selected, per-installation opt-in and D-010 gate; map Steam AppID to UUID, deduplicate across authorized profiles, batch current prices and lows (1–200 IDs documented), validate region/currency/edition/retailer/DRM/voucher/expiry. Show original offer link, current/previous prices as applicable, timestamps, provider-reported lows, Steam-specific lows, and local lowest comparable observation where permitted; clearly distinguish scopes. Missing DRM on third party unknown; strict alerts require confirmed Steam activation and comparable edition. Unknown/stale not zero. |
| ALERT-01 | M+O / 3,4 | Persistent in-app material compatibility alerts after source qualification. Saved target and price alert preferences remain mandatory. Automatic target-price and qualifying historical-low alerts move to provisional 1.1. Explicit rules, fresh matching evidence, rearm/cooldown policy, per-user read state, durable event deduplication across restart/retry. Optional restricted ntfy (O) independent of in-app center; no exact-once external delivery claim. No arbitrary destinations by standard users. |
| OPS-01 | M / 1–5 | Independent configurable schedule, manual refresh within quota, job queue/state/progress and provider health, last attempt/success, bounded timeouts/body/retries/concurrency and backoff/Retry-After. No duplicate same-scope concurrent jobs; revocation checked at execution/commit; restart safely recovers or marks interrupted jobs. |
| OPS-02 | M / 1,5 | SQLite versioned migrations, constraints, local disk, transactional import, consistent backup and restore per SEC-09; interrupted writes do not leave half-imported snapshots. No live DB on network shares or sync folders. |
| SEC-01–09 | M / 1,2,3,5 | Full accepted [security specification](SECURITY-PRIVACY.md), including bootstrap, local authentication, scope authorization, credentials, browser/network protections, supply chain, consent/retention/export/deletion, backup/restore. All acceptance rows mandatory before LAN release. |
| UI-01 | M / 2–5 | Branded dark-first gaming dashboard using canonical emblem and blue/silver/navy palette, responsive and accessible; Overview, Library, Game Detail, Discover, Backlog, Wishlist, Alerts and Settings/Health as features mature. No generic admin-template appearance. Active profile context, states and evidence clear. |
| CLI-01 | M / 1,5 | Trusted local operator CLI with help, init/migrate, import/sync, status, redacted diagnostics, bootstrap and account recovery as phases mature; backup/restore in 5. Meaningful exit statuses, no secret command arguments, documented permissions; no network auth bypass. |

## 4. Data and architecture contract

Use modular Python (proposed baseline 3.12+, test lowest supported and current selected runtime), FastAPI, Jinja2/HTMX, SQLite, TOML and Docker Compose. The maintainer-approved Compose v2 requirement permits supported functionally compatible successors, including signed APT-managed v5 for Mojito, with all effective isolation/resource/ownership/network/HTTPS requirements and Unraid portability preserved; this version decision grants no installation authority. No mandatory separate queue, cache server, JS build pipeline or database service. Supporting choices HTTPX, Typer, pytest, Ruff and streaming JSON parser are candidates; choose maintained compatible versions with reproducible locks. Architecture may evolve without changing these approved constraints.

Logical components: web/CLI -> authentication/authorization -> domain/application services -> repositories/SQLite; scheduler -> job services -> provider adapters -> validated normalized results -> transactional persistence -> alert/outbox. External requests outside write transactions; explicit scope passed at each boundary. Use a single coordinated writer or tested SQLite concurrency; foreign keys on each connection, bounded busy handling, local WAL if justified and tested. No concurrent unsafe migrations. Fail closed on unsupported schema versions.

Minimum logical entities (not prescribed exact table names):
- Application user, role, session digest, bootstrap/activation token digest, profile assignment, Steam profile and consent record; credentials via secure file reference or encrypted ciphertext (separate key).
- Shared game identity AppID, provider game mapping, metadata, aggregate reviews and compatibility observations with provenance, locale, timestamps and scope. No personal ownership or activity in shared metadata.
- Profile-owned library snapshot and membership, independent playtime fields, local annotations, achievements, wishlist, targets, device profiles, saved filters and user preferences; scope personal records.
- Offer/price observations, historical scope, retailer mapping and activation evidence; exact provider values with ISO currency, integer minor-unit interpretation verified, no binary float comparison of money.
- Sync job/run/checkpoint/health, consent/retention metadata, alert event/dedup key/outbox and per-user read state. No raw provider body persistence by default.

Required result taxonomy: complete success, partial success, valid empty, private/unavailable, unsupported, not found, denied/auth required, rate-limited, transient failure, invalid/schema mismatch, disabled/not configured; each carries source, scope, observed time UTC, last-success and freshness where meaningful. Never equate missing/invalid with zero. Preserve last-known-good under failure subject to retention/consent, display stale explicitly. Reconcile only authoritative scope. Separate data source time, fetch time and UI display time. Normalize safe typed values, preserve original provider identifiers, quarantine conflicts, validate before commit, idempotent unique keys. No provider HTML/scripts or untrusted launch commands. AppID identity not title-only.

## 5. Provider enablement and deferred validation

Detailed sources: [contract research](PROVIDER-TECHNICAL-VALIDATION.md), [public live evidence](PUBLIC-VALIDATION-EVIDENCE.md), [Steam authenticated evidence](STEAM-AUTH-VALIDATION.md), [ITAD authenticated evidence](ITAD-AUTH-VALIDATION.md). These are limited maintainer-run shape checks, not comprehensive qualification or provider approval.

The table preserves the original evidence and engineering gates. Use the [current integration matrix](phase-5-integration/README.md) for later S-1, R-1, A-1 and C-1/G1 evidence, accepted exceptions and remaining decisions. D-064 moves the ITAD gate to future activation.

| Provider/feature | Original observed evidence | Required gate before enabled use |
|---|---|---|
| Steam ownership/recent | HTTP 200 on consenting profile; valid unique AppIDs, count matches, platform field presence | Phase 1 synthetic failure/empty/partial/idempotence; verify units, timestamps, overlap, flags and permission; separately authorized bounded live acceptance |
| Steam reviews | HTTP 200 one anonymous title | Phase 2 validate score scope, zero/missing summary and throttling; no old endpoint |
| Steam achievements | Documented only; skipped | Phase 2 supported/unsupported and access checks |
| Store metadata/artwork/modes | Candidate only | Phase 2 permitted access and reuse rights, coverage/identity; placeholders and unknown fallback |
| Valve Deck/platform ratings | Candidate only | Phase 2 permitted interface, enum/reason mapping and coverage; link/unknown |
| ProtonDB export | Pinned archive HTTP 200, checksum, one member, 20-record prefix | Phase 2 bounded full characterization and predecessor overlap, versions/time units, counts/coverage, dedup, license obligations, streaming memory limits; separate cache and attribution |
| Exact ProtonDB tier | Candidate only | Phase 2 confirm permitted endpoint and contract or local evidence/link fallback |
| Steam wishlist | Candidate only | Phase 3 access/permission, pagination/privacy/completeness; manual baseline always |
| ITAD | Seven HTTP 200 requests, three AppIDs, three-ID batch, USD, historical lows | Phase 3 D-010 recheck, quota, mapping/DRM/edition/region, failure tests, batch splitting, compare historical scope; no claim max batch or bulk mapping verified |
| IGDB | Documented only | Phase 4 optional credentials, lawful use, external source mapping, time coverage; manual/unknown |
| ntfy | Documented only | Phase 3 optional admin-authorized restricted destination, one generic delivery test, failure/retry and privacy |

Each integration records dated terms and access/redistribution conditions, quota, request scope, field contract, consent, cache/retention, errors, fallback and test evidence. Disable if permission uncertain/denied; no scraping bypass or hidden provider access. ITAD initial personal-use attestation is not independent provider authorization; reassess if use/distribution/scale changes. No provider keys shared, no Steam IDs sent to pricing. Optional provider failure must not stop library, local management, recommendations or in-app alerts.

Proposed configurable starting schedules: owned/recent 12h; wishlist/prices 4h only if allowed and configured; compatibility check 24h (fetch archive only on version change or permitted cadence); metadata 7d; achievement refresh incremental/on demand; estimates 30d. Respect quotas and terms, no global catalog polling, no automatic outbound sync before consent. Retry only transient failures within a bounded budget; stop on auth/permission denial and respect Retry-After. Exact retry/timeout/freshness values documented with implementation and provider tests.

## 6. Nonfunctional and verification requirements

Targets below are proposed acceptance budgets, not measured results or promises for every host. Validate on a recorded representative Linux test environment, synthetic fixtures and fixed measurement procedure; document CPU/RAM, runtime, dataset, cache state and failures without exposing private host details. If target is missed, optimize or seek explicit exception; do not silently lower thresholds. Do not spend live provider quota or rely on hosted CI timing as a hard performance SLA.

| ID | Target and verification |
|---|---|
| NFR-01 scale | Synthetic 5,000- and 10,000-game libraries; at least two users and multiple overlapping profiles. Verify exact counts/unique keys, profile isolation, repeat import, bounded pagination (default 50, maximum 100 proposed), deterministic sorting and preservation of notes. No whole-library render or per-row network fetch on browse. |
| NFR-02 responsiveness | Proposed local warm-cache server-side p95 <=500 ms for paginated library/search/filter/game-detail (>=30 measured requests per case, excluding remote calls/artwork); initial synthetic 10k library import <=60 s excluding external calls/enrichment. Browse remains usable while jobs run; report cold timings and concurrent test results separately. |
| NFR-03 resources | Proposed peak process RSS <=512 MiB for synthetic 10k core import/browse exercise and <=1 GiB for pinned ProtonDB streaming qualification on representative host (record baseline and peak); no full dataset json.load, bounded record/decompression/storage limits, disk-space preflight and cleanup. Reassess budget if future archive size changes. |
| NFR-04 resilience | Inject interruption, malformed response, timeout, 429, auth failure, partial batch, DB contention, disk full, migration error, backup corruption. No unapproved deletion, duplicate events, corrupted DB, secret output, or automatic retry storm. |
| NFR-05 UI | Review synthetic screens at 1440x900, 1280x800 handheld, 390x844 phone; keyboard navigation/focus, labeled inputs, contrast target WCAG 2.2 AA for applicable controls/text, reduced motion, no page-wide horizontal overflow in primary views (table container exception); screenshot evidence with synthetic data. No formal accessibility certification claim. |
| NFR-06 privacy/security | All SEC-01–09 tests and negative cases; no provider traffic before opt-in; redacted logs/artifacts; no live credentials, personal records, actual hostnames or internal addresses in public repo. |
| NFR-07 operations | Reproducible supported install/upgrade, restart recovery, healthy/degraded status, documented backup/restore and rollback; default daily verified backup/14 copies, demonstrate fresh-host restore and measure recovery duration. No automatic public exposure or deployment. |

Test strategy: deterministic unit tests of parsers, scoring, classification and normalization; SQLite integration tests of migrations/constraints/transactions/scope/concurrency; HTTP test client for auth, CSRF, API/HTMX and error responses; fake provider transport with authored synthetic fixtures; UI/browser smoke tests in relevant phase; clean container and restore test in phase 5. Cover positive, negative, boundary, partial, restart and regression cases per acceptance ID, not merely coverage percentage. Report actual executed commands/results, skips with reasons and evidence references. Any test not executed is unverified. CI: standard GitHub-hosted runners only; PR and main checks with least privileges, immutable reviewed action SHA pins, dependency locks, lint/format/type checks as configured, tests, secret/dependency scans and container review as relevant. No secrets, live network provider tests, personal runner or automatic deployment. No fabricated passing results; failures block affected gate unless maintainer explicitly accepts documented exception.

## 7. Implementation sequence and authorization

Each phase requires explicit authorization, focused reviewable PRs, criteria-to-test traceability and end-of-phase review. No phase automatically advances on merge. Proposed subdivision below helps Codex work in bounded tasks; exact implementation may be split further. Development is local/synthetic; no real provider or host tests without separate authorization. No production data imported until protected setup and access safeguards are ready.

| Phase | Work package | Exit gate |
|---|---|---|
| 0 | Approve specification and evidence | PR #11 approved; explicit Phase 1 authorization recorded separately |
| 1A | Package scaffold, reproducible dependencies, CLI/config validation, synthetic CI | Install/run/test from clean checkout, hosted checks green; no server deployment |
| 1B | Schema/migrations, shared games vs profile data, centralized scope/consent boundaries and safe secret interfaces | Constraints, rollback, two-user isolation test, synthetic 5k/10k fixture generators |
| 1C | Steam adapters, manual import, idempotent persistence, job coordination and health | LIB-01, OPS-01 core, OPS-02 core, CLI core; fake transport tests and performance evidence. No real profile integration into an exposed service. |
| 2A | Protected setup/auth/UI shell; synthetic design review before extensive UI | SEC-02/03/04 applicable implementation and tests; no anonymous private routes; approved design sample |
| 2B | Library UI, reviews, metadata, achievements, compatibility and health | LIB-02, REV-01, META-01, LIB-03, COMP-01/03 gates/fallbacks; streaming scan and relevant provider validation under authorization |
| 3 | Manual/conditional synced wishlist, ITAD prices/history, alert rules/outbox and optional ntfy | WISH-01, saved targets and rules, privacy and restart/dedup. PRICE-01 and automated price alerts follow the revised allocation |
| 4 | Backlog, device profiles, recommendations, estimates, compatibility alerts | BACK-01, COMP-02/03, REC-01, LIB-04 and ALERT-01 remaining; explainability and uncertainty |
| 5 | Complete security hardening, container/install/upgrade/backup/restore, end-to-end acceptance | All mandatory rows, approved conditional exceptions, SEC-01–09, NFR and deployment/rollback evidence; explicit release and production authorization |
| 6 | Optional future scope | Separate approved requirements and threat/provider review |

Phase 1 explicitly excludes production deployment, actual account sync, public/LAN exposure, implementation of later UI/price/compatibility features, acquisition of additional credentials, automatic purchase or account write, and unrelated infrastructure changes. Secure abstractions and schema support future capabilities without premature full implementation. Test local loopback/synthetic fixtures as authorized only. Before any real account import into application, verify applicable security/consent/credential boundaries and obtain separate authorization.

## 8. Definition of done and change control

Every work package has an agreed scope, acceptance IDs, changed files, tests executed and evidence, limitations and rollback implications. Review changes on focused branches; never merge or deploy without authorization. Record material choices in DECISIONS.md; no copying unrelated code or private artifacts. Codex may choose module boundaries, maintained libraries, schema details, query/index strategy, test structure and CSS implementation consistent with constraints; document consequential tradeoffs. Ask for approval of changes to approved stack, phase scope, provider permissions, security/privacy, release requirements, external cost, network exposure or data retention. Do not make optional integrations a dependency for unrelated core work.

Release requires a maintained traceability matrix with each mandatory criterion passing, each conditional feature either qualified or specifically approved as blocked with tested fallback, optional configured integrations tested, unresolved security risks reviewed (no unexplained exploitable high/critical findings), documented install/upgrade/backup/restore, and maintainer sign-off. No claims of feature completion based only on documentation, schema or preliminary probes. No provider gate waiver implied by phase approval.

Open design choices: exact package dependencies and Python support range, schema and migration tooling, profile reconciliation policy within safe constraints, precise job quotas/freshness/alert rearm thresholds, vetted streaming parser, local proxy/cert procedure, tested resource budget, detailed visual mockups, and per-provider enablement evidence. Resolve in relevant phase; maintain review boundaries. No new external requests or code were necessary to prepare this consolidation.


## Phase 5 checkpoint traceability

The accepted tables above remain unchanged. The [Phase 5 release-readiness register](PHASE-5-RELEASE-READINESS.md) records current evidence, remaining mandatory blockers and proposed conditional exceptions without changing allocation or acceptance. Engineering checkpoint review, private operational installation and full public v1 acceptance are distinct. No actual provider/credential/cache/delivery/host/deployment/final-PR/merge/release authority follows from this checkpoint.
