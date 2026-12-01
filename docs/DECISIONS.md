# Decision log

## D-001 — Name and repository (accepted, 2026-11-29)

SteamCompass; public independent repository, MIT license. Preserve notices for any separately approved third-party dependencies. Do not use Valve branding in a way that implies affiliation.

## D-002 — Independent development (accepted, 2026-11-29)

Build from scratch. Steam Library Matrix must not be cloned, forked, imported or used as the implementation foundation. Independently implement the required behavior using appropriate public documentation and permitted dependencies.

## D-003 — Planning gate (accepted, 2026-11-29)

Establish project documentation first. Application coding and deployment are not authorized by repository initialization.

## D-004 — Stack (accepted, 2026-11-29)

Python, FastAPI, Jinja2/HTMX, SQLite, TOML and Docker; modular provider adapters. Exact dependency versions and implementation details remain open; the Phase 0 implementation gate remains in force.

## D-005 — Deployment and CI (accepted, 2026-11-29)

Always-on Linux host for initial use, Docker Compose portable to Unraid, local SQLite and standard GitHub-hosted CI only. Secure LAN access with no public exposure by default. Personal host details are kept outside the public repository. Do not attach personal self-hosted runners to this public project. No deployment automation yet.

## D-006 — External integrations (open)

Verify access, privacy, API terms, data licenses, rate limits and fallback behavior for each provider before adopting it. Pricing scope and notification mechanism are approved under D-009; concrete providers remain subject to feasibility review.

## D-007 — Product feature direction (accepted in principle, 2026-11-29)

The original fourteen-feature set is the intended product scope: inventory, playtime, backlog, ProtonDB, Deck compatibility, artwork, wishlist, current and historical pricing, multiplayer classification, reviews, achievements, completion-time estimates and hardware-specific observations. Data access, terms, exact acceptance criteria and release priority remain open. This does not authorize coding.

## D-008 — Visual direction (accepted, 2026-11-29)

A polished, modern, dark-mode gaming dashboard with a purpose-built gaming-library feel, not an administration interface. See UI-DESIGN.md for proposed interaction and visual details, which remain subject to review.

## D-009 — Operating and product defaults (accepted, 2026-11-29)

Design for multiple Steam profiles from inception; Steam and authorized Steam-key retailers; configurable unattended synchronization; in-app notification center and optional ntfy; no mandatory AI (optional future integration); general public adoption; no mandatory paid APIs or subscriptions. The authentication model, provider selection and integration details remain open. This decision does not authorize coding, deployment or live account probes.

## D-010 — Initial pricing provider and adoption scope (accepted, 2026-11-29)

Select IsThereAnyDeal (ITAD) as the initial pricing provider. The intended initial use is small-scale, noncommercial, self-hosted personal library intelligence, potentially a single installation; public source availability is not a commitment to marketing, a hosted service or a separate public web presence. The maintainer considers supplementary pricing functionality distinguishable from a competing public price-comparison service. This is a project decision, not a determination of ITAD's interpretation or evidence of permission.

Proceed with provider-independent design and ITAD as the selected candidate rather than requiring written clarification as a prerequisite to further planning. Before registration, live activation or distribution of an enabled integration, review current applicable terms and registration requirements, confirm the contemplated use is permitted, and resolve material ambiguity with the provider if necessary. Respect quotas, attribution, affiliate links, caching and retention restrictions, and use individually authorized credentials. Disable the integration if access or permission is denied. Keep pricing optional and monitor only user-selected games; do not operate a centralized price service or distribute provider data or keys.

Defer CheapShark unless ITAD proves unsuitable. Reassess ITAD terms and seek clarification as appropriate if adoption, publicity, polling scale, commercial plans, provider policy or distribution model materially changes. This decision supersedes the original recommendation to obtain written clarification before proceeding with planning, but does not waive provider terms or authorize live probes, coding or deployment. General-purpose multi-profile architecture and public source remain approved; active promotion is not planned.

## D-011 — Security, authentication and privacy (accepted, 2026-11-29)

Use local application accounts, protected first-run bootstrap, administrator and standard-user roles, explicit profile assignments, revocable server-side sessions, protected local provider credentials, authenticated TLS LAN access and least-privilege Docker deployment. No telemetry, mandatory MFA or external identity service. Provide consent, scoped export/deletion and consistent configurable local backups. See [security specification](SECURITY-PRIVACY.md) for accepted controls, defaults and acceptance gates. Maintainer approved PR #6; implementation and deployment remain unauthorized. Exact libraries and operational tuning remain open.

## D-012 — Remaining provider qualification and v1 acceptance baseline (2026-11-29)

**Accepted sequencing:** The maintainer approved deferring remaining provider tests to the development of the relevant features after PR #10. Limited live Steam and ITAD evidence establishes feasibility of tested paths only. No optional or conditional provider should block provider-independent foundation work; no unresolved gate is waived. Alternative of qualifying all external services before core development rejected as unnecessarily delaying foundation work.

**Accepted baseline (PR #11, merged):** Adopt [V1-ACCEPTANCE-SPEC.md](V1-ACCEPTANCE-SPEC.md) as the consolidated requirements, release allocation, acceptance criteria and phase gates, approved by the maintainer. Quantitative performance budgets and detailed phase subdivisions are accepted requirements, not measured results; existing approved security and provider decisions remain in force. Phase 1 implementation requires separate explicit authorization, and live tests/deployment require relevant separate authority.

New entries should record date, status, rationale, alternatives and consequences. Supersede rather than silently erase accepted decisions.

## D-013 — Phase 1A authorization and foundation choices (accepted, 2026-11-29)

The maintainer explicitly authorized Phase 1 implementation restricted to Phase 1A after PR #11 merged at `fe3fd82a9389666e0f241874a14923742bafa432`. Stop after Phase 1A for review; Phase 1B/1C, later phases, real account integration, further live provider requests and deployment remain separately authorized. Keep the same local project folder across all phases; branches stay in this checkout. Historical provider evidence retains its original scope and is not new authorization.

Choose Python >=3.12,<3.15 (Linux CPython 3.12, 3.13 and 3.14 verification matrix), uv 0.13.10 with committed universal uv.lock, pinned Hatchling build backend, FastAPI and Uvicorn. Defer Python 3.15 until separately verified. Standard-library argparse, tomllib and frozen dataclasses suffice for current CLI and typed settings; Typer and additional validation libraries are unnecessary direct dependencies. Defer Jinja2/HTMX until UI work and SQLite until 1B; do not create placeholder components. No architecture change.

Configuration selects explicit path, then STEAMCOMPASS_CONFIG, then XDG_CONFIG_HOME/steamcompass/config.toml (default ~/.config), then defaults only when the implicit user file is absent. Files do not merge; explicit missing files fail. Only server.port is supported; loopback bind is fixed, provider settings/secrets rejected. Do not echo input keys, values, file paths or parser exception contents in diagnostics. Credential storage remains deferred.

Use pytest, Ruff, strict mypy on application source, offline detect-secrets and pip-audit on locked dependencies. Security scans are initial checks, not proof of complete security acceptance. CI uses hosted ubuntu-24.04, read-only permissions, no persisted checkout credentials and no secrets/deployments/live providers. Verified official release refs and inspected action.yml for checkout v6.1.0 (`d23441a48e516b6c34aea4fa41551a30e30af803`) and setup-python v6.3.0 (`ece7cb06caefa5fff74198d8649806c4678c61a1`); both use node24. No third-party product implementation or assets imported.

## D-014 — Phase 1B authorization and persistence choices (accepted, 2026-11-29)

Maintainer accepted Phase 1A and merged PR #12, then explicitly authorized Phase 1B only. Verified baseline `a9bef02107708c9dc4a1ef958ffb364dbbc118a2`. Continue in the same project folder on codex/phase-1b-database. Phase 1C/later work, real accounts/credentials/providers and deployment remain separately gated. Phase 1A's historical authorization limits are superseded only to this extent.

Use stdlib sqlite3 (SQLite >=3.37 STRICT), no ORM/dependency change. Prefer explicit execute/BEGIN IMMEDIATE/COMMIT/ROLLBACK over executescript and implicit Python transactions. Choose DELETE rollback journal + FULL durability and 1000ms busy timeout; one writer coordinated by SQLite across thread-owned connections, no shared connection or retry loop. Defer WAL until concrete workload/sidecar/backup qualification. Database path selects explicit CLI then TOML then XDG data directory; only explicit init creates a protected file. Read-only status never migrates or creates.

One immutable production migration; application_id/user_version plus ordered statement checksums, schema-catalog comparison and integrity checks reject unrelated/newer/altered files. All pending migrations and ledger changes form one transaction. Test-only upgrades demonstrate preservation; do not invent production migrations. Stable local user/profile IDs use AUTOINCREMENT; shared AppID and profile-specific records stay separate. No automatic ownership deletion, counters nullable/independent, raw last-played evidence, annotations separate. Initial profile provisioning requires explicit owner confirmation; current consent state has notice/scope/timestamp/provenance. Full audit and authentication remain deferred.

Trusted internal actor handles carry identity only, bound to a Store; persisted role/enabled state and profile assignment are checked in each transaction. Host provisioning is distinct from personal repositories and has no web route. Writer/revocation ordering follows SQLite's write transaction order. CredentialAvailability is only a local presence interface with fake implementations; no secret storage/reference table, custom encryption or provider enablement. See [database design](DATABASE.md) for schema, limits, future additive evolution and independently verified SQLite references.

## D-015 — Phase 1C synthetic engine and coordination (accepted, 2026-11-29)

Maintainer accepted Phase 1B and merged PR #13; explicitly authorized Phase 1C implementation/synthetic verification on baseline 75dbbb65c205bb1e36cf270234e9ca0d2b717cae. Same folder/branch workflow; Phase 2A and all real accounts/credentials/provider requests or deployment remain gated. Historical provider evidence is not new adapter acceptance.

Promote existing locked Pydantic HTTPX2 2.16.2 from development to runtime rather than adding a second client or upgrading unrelated packages. Injectable mock transport exercises official Steam GET contracts, bounded JSON and deadlines; actual dispatch stays behind an unfulfilled non-configurable gate. No secret discovery/storage/arguments. Gated TLS settings are checked through a fake backend. Provider field semantics and live error/visibility qualification remain explicitly pending.

Append migration v2; preserve v1. Separate field-level evidence avoids falsely refreshing retained values. Backfill old values with NULL exact time and explicit uncertainty; newer evidence wins, equal-time conflicts retain first value and flag uncertainty. Atomic snapshot+metadata+library+membership+job commits replace independent writes in the engine. Never delete ownership; comparable complete owned scopes only record not_observed. Recent activity never creates ownership. Manual CSV/JSON is versioned/source-labeled and requires explicit scoped commit.

Use SQLite single-flight uniqueness and 60s fenced leases, explicit expiry recovery, persistent provider-wide throttling/retry eligibility and schedules under persisted user principals. No in-memory-only locks or implicit worker elevation. Recheck consent/access/claims before requests/retries and inside commit. 3 attempts/30s accumulated execution, 10s request deadline, persisted long Retry-After; no sleeping or unattended service. Starting cadence 12h; configurable 1–168h. No exactly-once network claim. See STEAM-ENGINE.md and PHASE-1C-IMPLEMENTATION.md for policy, synthetic evidence and limitations.

## D-016 — Targeted Phase 1C acceptance corrections (2026-11-30)

Maintainer authorized SC-1C-01–04 corrections on the existing PR #14 branch and checkout, synthetic verification and publication only. No merge, Phase 2A, live dispatch/credentials or deployment authority. These policies supersede the corresponding D-015 implementation details; acceptance remains the maintainer's decision.

Append migration v3; both published v1 and v2 remain immutable. Prefer explicit additive upgrade over revising unmerged v2 and resetting synthetic databases. Preserve attributable private metadata locally; quarantine legacy private cells in a host-only table with no reader API before removing them from shared facts. Unattributable cells cannot safely be assigned to a profile. Previously overwritten v2 values and full historical item sets were not retained and cannot be reconstructed. Preserve existing inventory, metrics, notes and snapshot records. Legacy scope heads retain their time barrier with explicit conflict/uncertainty until strictly newer complete evidence. Existing outstanding jobs are cancelled and old schedules removed because their historical authorization cannot be reconstructed; explicit resubmission/recreation is required. Provider cooldown remains intact. Back up before explicit migration; rollback requires restoring a matching v2 backup with its matching application version, never down-migrating a v3 file.

Treat names/icons from all private library responses, including Steam and manual files, as profile-local metadata. Only trusted host provisioning establishes shared public metadata. Global identity placeholders have null names/icons, source identity and a documented epoch sentinel (unknown, not an observation); private activity must never refresh them. Authorized local reads combine local fields with independently established public fallbacks. Shared evidence carries only independent public provenance; local snapshot IDs/times stay scoped. This deliberately favors isolation over deduplicating private response names.

Persist a valid 429/503 Retry-After as a provider-only maximum before job authority/budget checks. A terminal, revoked or expired job cannot erase that cooldown or commit personal results. Preserve bounded attempts, leases and retry policy. Scope heads and per-snapshot AppID sets prevent older evidence inserting newly confirmed membership after a newer comparable complete/empty set. Preserve the historical positive observation, use the head's absence time/reference, and never delete ownership. Equal-time incompatible sets retain first accepted membership, flag conflict and report partial; a new equal-time AppID absent from the retained head is not_observed with conflict, not newly confirmed. Equal-time partial positives followed by complete absence are also conflicted. Incompatible scopes and manual membership remain independent. Strictly newer comparable complete evidence resolves membership uncertainty.

Persist identity, assignment and exact-scope consent revisions through SQLite triggers (including revocation tombstones), capture them on jobs/schedules, and compare at claims, dispatch/retries, ticks and fenced commit. Regrant/reassignment never renews old work. Explicit new work may replace the invalidated active job. Conservative invalidation on any relevant update is intentional. This is execution invalidation, not the future authentication/session or consent audit implementation.

Partial outcomes preserve last_success (complete retrieval only) and last_complete (latest unconflicted complete owned-scope observation time). Replays do not advance last_complete. Manual CLI conflicts report committed-with-conflicts/partial and exit 5. No future UI implementation.

## D-017 — Authorized Phase 2A authentication and visual checkpoint (2026-11-30)

Maintainer accepted corrected Phase 1C and merged PR #14 at `2c69543`, then explicitly authorized Phase 2A synthetic development. Same folder; one `codex/phase-2a-auth-ui` branch. Implement 2A.1 and a limited working 2A.2 sample, commit reviewable evidence, then stop for explicit visual approval before 2A.3. This supersedes previous Phase 2A prohibitions only within that scope. No live providers/real account imports/provider credentials, Phase 2B or deployment authority.

Use additive v4; preserve all released migration statement values/checksums. Credentialless legacy identities remain inaccessible until explicit trusted-host recovery; otherwise bootstrap a new unique administrator without modifying legacy roles/records. Use maintained argon2-cffi, Jinja2 and python-multipart; development-only pinned Playwright for actual browser evidence. Argon2id 19 MiB/2/1 and two persistent hashing slots; NFC with whitespace preservation, 15–256 code points/1024 byte bound. Vendor Django's maintained locally available common-password list with BSD license and pin provenance. No custom cryptography, external password checks or external identity service.

Choose digest-only opaque SQLite sessions and bootstrap/activation tokens; reject JWT/Redis/additional services as unnecessary. Persist revocation on identity/assignment/password changes with triggers; inspect session/admin/recent authority inside administrative write transactions and protect the last enabled credentialed admin. Fixed development HTTP loopback origin; HTTPS/proxy/LAN unsupported pending qualification. Use separate persisted CSRF digests and strict unsafe Origin checks, bounded forms, local assets and strict CSP. HTMX eval/script/history disabled. No general public catalog endpoint over private-only identities; scoped joins only.

The isolated foreground demo requires ordinary authentication and an operator-chosen synthetic password; it creates disposable records separate from normal instances. Original CSS geometry for local art avoids external/commercial covers and new artwork dependencies. Normal dashboard remains a minimal protected landing page until approval. Full credential storage, account/profile deletion, HTTPS/LAN and production backup/restore remain gated, not delivered. Detailed parameters, tradeoffs, evidence and resume instructions: PHASE-2A-IMPLEMENTATION.md.


## D-018 — Phase 2A.3 approval, identity transitions and browser isolation (2026-11-30)

Maintainer explicitly approved the screenshots and authenticated working demo, accepted continuation review of a06fdd6, and authorized remaining 2A.3 on the same branch/checkout through final PR/hosted review. Prior intermediate HOLD is superseded only for this scope. Do not merge or proceed into Phase 2B/live providers/real data/deployment.

SC-2A-01: use validated SteamID and Consent records with canonical UTC ISO timestamp inside the same onboarding/profile write transaction; no implicit provider consent or assignments. Additive v5 repairs known numeric browser local-consent timestamps (writer marker/scope/numeric bounds) to UTC ISO at SQLite millisecond precision, preserving other record fields. v1–v4 remain immutable. SC-2A-02: conservatively withdraw all pending invitations at v5 upgrade and on every later identity update through a trigger, including no-op updates. Only explicit recent-authenticated admin reissue to an enabled credentialless account can authorize a new token under its current role. No invitation-based reset of active credentials. Correct last-admin protection to guard credentialed administrators, avoiding a false prohibition on withdrawing a pending admin invitation.

SC-2A-03: capture persisted identity revision in the read transaction before password verification; compare the same revision and unchanged password hash under the session-creation write lock. Any intervening identity update, including disable/re-enable or role change, rejects the login. Login completing first precedes later administrative revocation; that later write revokes its session. Existing assignment/consent/job revisions and password-reset race guard remain intact.

SC-2A-04: typed session-missing/expiry/revocation, recent-auth, CSRF and temporary-capacity failures. Fixed login/reauth destinations for browser/HTMX; no user-controlled return URL or replay of sensitive forms. Authenticated authorization denial remains branded 403; CSRF and hostile origin retain denial. Self-revocation/authority/password changes give usable subsequent sign-in. SC-2A-05: separate synthetic-demo cookie names by demo port to prevent accidental collisions. Cookies remain hostname scoped and are sent across ports; naming, HttpOnly, SameSite and an alternative port do not isolate mutually untrusted same-host services. Dedicated trusted hostname/origin, qualified HTTPS/cookie isolation and ingress acceptance are prerequisites before real data or deployment. Do not alter host DNS/proxy/Docker/firewall.

Complete normal Overview with bounded profile-scoped records and real nullable metrics, source/uncertainty/freshness and redacted disabled-provider status. Keep the isolated foreground demo, port reservation, hidden password and graceful interrupt cleanup. No dependencies added; no Node build, providers, full Library/details, reviews, pricing, recommendations or operational deployment. See final implementation evidence and acceptance mapping.

## D-019 — Phase 2B authorization and synthetic qualification checkpoint (2026-11-30)

Phase 2A accepted and PR #15 merged at bb995dc; accepted head f913db2 is an ancestor. Maintainer explicitly authorizes Phase 2B implementation, synthetic verification, public technical documentation/source/license research in the same checkout/branch. Live probes, actual datasets, personal credentials/accounts/imports, activation, deployment and Phase 3 remain distinct gates. See PHASE-2B-IMPLEMENTATION.md and the concrete PHASE-2B-PROVIDER-QUALIFICATION.md proposal. No premature final PR just to run hosted CI.

Use additive v6, retaining exact v1–v5 checksums. Public normalized metadata has field-level comparable observation/source/scope/conflict evidence and nullable query projections; no private response names are promoted. Frozen normalized values prevent post-validation mutation. Review triplets and their fixed all-language/Steam-purchase-only/off-topic-excluded scope move together. Public placeholders do not establish provenance. Shared schema definitions and private achievement progress/attempt status are distinct; failures preserve success, exact-scope persisted revisions fence dispatch/commit, and no renderer dispatches work.

Bounded server-side Library SQL starts from an authorized profile; exact membership is checked before detail enrichment/cache lookups so absent and another profile's private-only AppIDs use the same denial path. Parameterize values, whitelist identifiers, escape LIKE metacharacters, explicit null ordering and AppID ties. Page 50 by default, hard 100; no full-library rendering. Notes use existing CSRF and persisted session/access checks in the write transaction. Return context is reconstructed from validated fields, never an arbitrary redirect URL.

New on-demand enrichment jobs use a separate additive table because existing released sync-job kind/scope contracts are library-engine-specific; they share the existing Steam provider cooldown rather than introduce independent upstream budgets. No startup worker, activation flag or browser refresh button is added. At most one request/run, three attempts/job and fenced 30-second lease; achievements have separate schema/progress dispatches. Independent injectable synthetic cadences are 1 hour–7 days (default 1 day), restart-safe pending jobs and explicit recovery. Further activation and recurring integration remain gated.

Use maintained ijson 3.6.0 with pre-parser record/depth/byte guards; one explicitly named regular JSON TAR member, no filesystem extraction, no PAX/GNU extension allocation, streaming gzip checksum/truncation checks. Entire real array is never loaded. Only invented schema generation is currently normalized; historical real generations are quarantined until qualified. Coarse sanitized-observation digests can conflate identical reports and undercount; no reporter identity/fingerprint/free text is retained. Whole generation replacement avoids assuming monthly exports are disjoint. Separate cache/staging SQLite, exclusive OS import lock, short batch transactions, primary DB never write-locked by report import, fsynced completed file and atomic replace; retain previous inode for rollback on publication/directory-fsync failure. Next import removes abandoned staging after process death. Forced host loss cannot promise durable cleanup.

Treat real derived cache conservatively under ODbL/DbCL, separate from MIT code and all personal/auth records; attribution and an explicit derivative access/distribution decision are required before real-cache activation/public use. No dataset or raw report bundle. Valve Deck, native Linux and community local analysis remain independent; unavailable is never unsupported, no official tier/FPS/probability inference. Overview presents exact scope observation/retrieval/conflict context, not maxima as whole-library currency or cross-scope entitlement counts.

## D-020 — Bounded A+B authorization, scope correction and archive fail-stop (2026-12-01)

Maintainer authorized the reviewed A+B proposal only, on the same branch/checkout, keeping C/D and final acceptance closed. Correct the purchase-scope interpretation before requests: numeric purchase_type0 and the existing persisted numeric scope identifier mean Steam purchases, not all purchases. Retain that valid identity and immutable v1–v6; no migration or in-place relabeling. Hide incompatible aggregates with qualified read projections and require exact scope in cache reuse. Comparison uses1. Qualifier scripts are separate explicit developer operations, never app live-transport construction or CI provider calls.

A completed exactly8 anonymous bounded requests with reconciled summaries and advertised600s caching; no unobserved error/zero/rate-limit behavior is qualified. B verified one October compressed archive/Git-object hash/SHA256/member pin, then stopped with an insufficiently diagnosed ValidationError. It removed all temporary data; no retry/November request/normalizer/cache activation. Do not infer the failed guard, complete record statistics or actual resource high-water. Repair failure diagnostics and test with invented data; future passes preserve fixed guard labels/partial counters/resources and use an in-memory staging rollback journal within the same active address-space/RSS ceiling. Kernel memory/file caps, SQLite/stream budgets and alarms remain. No new actual pass under the stopped authorization.

Ordinary user achievement keys belong on the public API host; the partner host requires publisher keys according to Valve's overview. Correct mock URLs only; authenticated requests/credential lifecycle remain closed. Full report characterization, real normalization/counting/overlap and ODbL/DbCL licensed-cache/public-use decisions remain HOLD. Exact next permission is the bounded diagnostic reacquisition described in PHASE-2B-QUALIFICATION-RESULTS.md; no automatic further A calls, app activation, PR, deployment or Phase3.

## D-021 — Category B diagnostic continuation stops at record guard (2026-12-01)

Maintainer separately authorized one pinned October reacquisition and conditional November, with no retries or ceiling increases. Implement and synthetically verify SC-2B-Q01–Q05 before dispatch: fixed established identity, exclusive durable continuation ledger, redacted actionable diagnostics, shared exact-digest eligibility counters and explicit safe field-name allowlist. Retain all prior cases and immutable migrations. Original ledgers remain byte-identical.

October identity and member verified, then the encoded-record counter reached 131,073 bytes against the unchanged 128 KiB ceiling. Emitted count 69,041 is a lower bound with parser read-ahead, not an exact offending record index. Full report length, full statistics and cross-export overlap remain unknown. One additional acquisition consumed; no November, retry or cache publication. Protected temporary files were removed. The old failure remains independently undiagnosed. See PHASE-2B-B-CONTINUATION.md and its separate aggregate ledger.

Final Phase 2B HOLD remains. Any bounded oversized-record handling or ceiling change requires explicit policy review, synthetic verification and fresh acquisition authority. No silent skip, raised limit, further Category A request, C/D work, personal data, activation, redistribution, deployment, PR, merge or Phase 3.

## D-022 — Qualification-only bounded oversized-record quarantine (2026-12-01)

Maintainer reviewed ccf6001 and explicitly approved Option 2, with a fresh one-request October budget and one conditional November request, no retries. Preserve original three ledgers. Keep 128 KiB materialization and all other caps. Qualification tooling uses an independent byte-stream grammar validator, bounded discard, exact decoded duplicate-key checks with fatal bounded tracking, strict UTF-8, complete record boundaries/lengths, and mandatory archive integrity. No oversized content goes to the materializing backend/canonical HMAC or disk. Maximum 1,000 exclusions during processing and 0.1% after full validation; completed policy failure retains aggregates, marks HOLD and prevents November.

Total population includes oversized reports; semantic/schema/AppID/date/context and canonical/coarse overlap populations explicitly exclude unassessed oversized content. Content equality is not persistent identity. No real semantic normalizer or application importer policy is activated. Both actual streams completed with three oversized exclusions each: 395,467/400,906 total; policies passed and all ordinary semantic normalization remains unqualified. Eligible canonical overlap395,297 shared/5,439 November-only supports whole-generation replacement. Exactly two new acquisitions, no retries; cleanup and all prior ledgers verified. See PHASE-2B-B-QUARANTINE.md for actual results, preflight and remaining integration/license decisions. Preserve final Phase 2B HOLD, no final PR, merge, deployment, C/D or Phase 3.
