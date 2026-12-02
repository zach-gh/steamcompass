# Database and persistence foundation (Phase 1B)

Current bounded Phase 2B completion: [scope and final evidence](PHASE-2B-FINAL.md), [outstanding mandatory/conditional v1 requirements](OUTSTANDING-REQUIREMENTS.md). Context-only engineering acceptance is distinct from interpreted outcomes, operational activation, public-use licensing and production acceptance. Historical dispositions below remain evidence of their original checkpoints.

This is internal persistence for synthetic development. No provider adapter, real account import, authentication, private web endpoint or deployment is authorized. Host-operator Python provisioning APIs are trusted infrastructure, not login. The process-health endpoint remains independent of the database.

## Location and lifecycle

Database commands select `db --path ABSOLUTE_FILE`, then `[database] path` from the selected TOML, then `$XDG_DATA_HOME/steamcompass/steamcompass.sqlite3` (default `~/.local/share/steamcompass/steamcompass.sqlite3`). Explicit paths must be absolute; no implicit current-directory database and no credential discovery. TOML config selection retains the Phase 1A precedence. XDG_DATA_HOME must be absolute when used. Path resolution does not create files. Config validation, package imports, ordinary status and `/health` neither open nor initialize a database.

`db init` alone can create a file and parent directories; newly created immediate parent is mode 0700 and file mode 0600, subject to stricter umask. Existing parent permissions are not changed; operator must provide a protected local directory (including ancestors). Existing databases are validated before migration. Init/migrate never adopt an existing empty, unrelated or corrupt file. A failed first initialization can leave an empty/uninitialized file; inspect it locally and explicitly remove it only after confirming it is disposable before retrying. Do not automatically delete a file another initializer might be using.

`db migrate` opens an existing file in SQLite URI `mode=rw`; `db status` uses `mode=ro`. Both avoid file creation. URI encoding protects literal `?`/`#` filename characters. Status distinguishes absent, initialized, outdated, newer unsupported, invalid, busy and unavailable. It checks migration history/catalog, quick_check and foreign keys. An absent/outdated database is never automatically initialized/migrated. Read-only status may report unavailable if recovery needs a writable connection or access is denied; it does not attempt recovery writes.

Use local storage only. SMB, NFS and continuously synchronized folders are unsupported for the live file. The application does not inspect mounts, change host services or guarantee filesystem durability. No production backup/restore service exists yet; copying a live DB file is not a supported backup workflow.

## Connections, transactions and errors

Use Python stdlib sqlite3, SQLite >=3.37 (STRICT tables); no ORM or new dependency. Every transaction owns a fresh connection on its calling thread; no pool or shared cross-thread connection. All connections enable/verify foreign keys and set synchronous=FULL and trusted_schema=OFF. Read transactions use `BEGIN`; mutations and migrations use `BEGIN IMMEDIATE`. SQL COMMIT/ROLLBACK are explicit with Python `autocommit=True`. Statements run individually through execute, never executescript. Every exit closes the connection; exception/BaseException paths roll back. Values always use SQL parameters; no user-generated SQL identifiers or scripts.

Rollback-journal DELETE mode is the supported format for 1B. It avoids persistent WAL/shared-memory lifecycle and permits genuinely read-only status without sidecar creation. SQLite serializes writers across connections/processes; reads may briefly block writer commit. Busy timeout is fixed to 1000ms in application operations, with no outer retry loop; trusted tests may select 0–5000ms. Connection timeout bounds lock waiting per SQLite operation, not total command runtime or filesystem stalls. WAL can be evaluated in a future authorized package with concurrent-reader/backup tests; no claim that DELETE is optimal for later workloads. Existing non-DELETE databases are rejected, not silently converted.

DatabaseError exposes only a fixed state/category: absent, outdated, newer unsupported, invalid, unavailable, busy or constraint rejected. SQL messages, values, paths and connection details are not printed. ValidationError and AccessDenied similarly contain fixed labels. These are trusted internal APIs; raw SQLite errors are translated at the connection boundary. Unknown filesystem/IO failures report unavailable. There are no SQL trace callbacks or personal record logs.

Revocation ordering: personal mutations take the write lock before resolving actor role/assignment and retain it through commit. If a write owns the lock first, it commits before a subsequent revocation; if revocation commits first, the write is denied. Reads use a consistent transaction snapshot and may finish a read that began before revocation. The next operation must resolve permissions again. No cached actor role or reusable authorization result. Long/network work is excluded from these transactions. No exposed network interface can mint or impersonate actors.

## Migration integrity

The private file-format marker is `PRAGMA application_id = 0x53434D50`; `PRAGMA user_version` tracks the schema version. `schema_history` contains one ordered row per version with SHA-256 over the canonical JSON array of exact migration statements and a UTC application timestamp. There is one production migration, v1. Never edit it after release; append a deterministic migration instead. The marker/checksum is accidental-change detection, not tamper resistance against a trusted host administrator.

Each migration run takes BEGIN IMMEDIATE before inspecting the version. The full pending sequence, history rows, application marker and user_version commit atomically. Checks reject newer versions, gaps/reordering, changed checksums, missing/altered tables/indexes and foreign-key violations. Expected schema catalog is reconstructed from the ordered migrations in a disposable in-memory database and compared to the selected file; no production data is copied there. Unsupported or malformed migration definitions fail closed. Future data transformations must remain deterministic; update verification deliberately if they require a different catalog reconstruction strategy.

Independent test-only v2/v3 transformations prove ordering, idempotence and preservation; they are not production migrations. Another test creates a table and modifies an existing row, then fails: table, row change, history and version all roll back. Concurrent migrations on separate connections serialize. Concurrent first initialization safely permits one creator; a competitor can succeed afterward or report invalid/busy while the first file is unclaimed. An actual killed subprocess verifies an uncommitted ordinary write is absent after reopening. This is separate from exception rollback and does not qualify power loss, disk full, interrupted migration, filesystem failure or production restore.

## Model and data dictionary

```mermaid
erDiagram
    app_users ||--o{ profile_assignments : assigned
    steam_profiles ||--o{ profile_assignments : accessible
    steam_profiles ||--o{ profile_consent : records
    steam_profiles ||--o{ library : owns
    games ||--o{ library : identifies
    library ||--o| annotations : preserves
```

| Table | Fields and invariants |
|---|---|
| schema_history | version PK, checksum, applied_at UTC; mirrors user_version and exact ordered migration history. |
| app_users | id stable local integer PK AUTOINCREMENT; normalized ASCII username unique (1–64; letters/digits/dot/underscore/hyphen), role admin/standard, enabled 0/1. No password/session/bootstrap fields yet. |
| steam_profiles | id stable local integer PK AUTOINCREMENT; steamid unique canonical ASCII decimal TEXT, 1–2^64−1, no leading zero. Decimal validation does not establish Steam account existence/ownership. Synthetic tests use small invented numbers. |
| profile_assignments | (user_id, profile_id) composite PK and FKs; many-to-many access, no automatic assignment from a SteamID. |
| profile_consent | (profile_id, scope) PK; granted/revoked, changed_at UTC, notice_version, explicit confirmation/provenance. Current state only; full historical audit/notice UX deferred. Initial profile provisioning requires a granted owner confirmation. Missing/invalid/revoked records fail prerequisite checks. |
| games | appid integer PK 1–2^32−1; nullable name/icon_reference; source and observed_at UTC. Icon reference is opaque metadata, never fetched/executed. No ownership, playtime, notes or profile activity. Identity by AppID, never title merging. |
| library | (profile_id, appid) PK and FKs; independent nullable total/recent/windows/linux/macos/deck/disconnected minutes plus last_played_raw; source, observed_at UTC and opaque snapshot_reference (1–128) scoped to this membership. Presence represents observed ownership, not purchase proof. |
| annotations | (profile_id, appid) PK/FK to library; note <=4096. Separate from provider updates; no implicit deletion/cascade or complete backlog schema. |

Typed entry points reject bool-as-int, floats, numeric strings, negatives and overflow. SQLite STRICT/FK/CHECK/unique constraints independently protect persisted structure; Python bool must be rejected before binding since sqlite3 binds it as integer. Nullable counters distinguish unknown from known zero. Maximum stored counter/raw timestamp is signed 64-bit; no platform-counter summation, last-played conversion, sentinel interpretation or completion inference. `last_played_raw` corresponds to observed rtime_last_played evidence; total/recent and platform fields correspond to independently observed playtime fields in [Steam evidence](STEAM-AUTH-VALIDATION.md). Units and timestamp semantics still require Phase 1C qualification.

Updates are atomic per batch, idempotent on profile+AppID and never delete ownership. `None` on update means no new evidence and retains prior known values; numeric zero updates to known zero. Source/observed_at/snapshot_reference describe the latest submitted row observation; individual field freshness and full authoritative snapshot state remain Phase 1C work. This is not a reconciliation engine and cannot claim completeness or authorize removal. Annotation updates are independent. Profile results/counts use explicit profile predicates; library queries have stable AppID keyset pagination, default 50/max 100 and the composite primary-key index.

## Trust, consent and credentials

Store.trusted_actor resolves an enabled persisted local user and binds its handle to that Store. Only trusted host code/future verified authentication may call it; a claimed numeric ID from a network caller is insufficient. Actor carries no role claim. Each personal operation checks the bound handle, rereads enabled state/role and verifies the requested profile exists and is assigned, unless persisted admin role grants access. Unknown/disabled users, removed assignments, nonexistent profiles, missing/foreign handles and ID substitution deny access. Even private counts/queries require scope. HostRepository has explicitly named trusted provisioning and shared-metadata operations; it is not an admin web authorization bypass. There is no public list-all-private-data repository or new web route. SQL access and Python internals are not a sandbox against malicious host code.

Consent revocation disables prerequisite checks for the matching provider scope but does not erase local data or remove separately assigned local access. CredentialAvailability is a local presence-only protocol with synthetic test implementations; the default is unavailable. No reference or secret table is needed yet. sync_prerequisites checks configuration, actor/scope, valid consent and a locally available credential abstraction in a transaction. A True result is ephemeral, not provider permission or a reusable sync grant. No provider is implemented/enabled; future workers must enforce provider terms, opt-in, consent, credential and authorization gates at execution/commit. A non-secret credential reference alone will never establish availability or provider permission. Real protected files/encryption/key lifecycle remain deferred; no secret material or arguments accepted.

## Additive evolution

Keep local user/profile IDs stable for future password/session and assignment history. Add achievements, backlog statuses/tags, devices and wishlist/targets with explicit profile FKs; shared definitions/compatibility observations use AppID and provenance. Pricing references shared AppID/provider mappings and separately scoped offers; jobs/health carry profile/provider scope and consent checks. Alert events/outbox and per-user read state reference their distinct identities. Future snapshot/job tables can qualify snapshot_reference and completeness without rekeying library records. No empty feature tables exist today. Backup/restore and schema upgrade qualification remain future acceptance gates.

Sources checked for implementation behavior: [Python sqlite3 transaction control](https://docs.python.org/3.12/library/sqlite3.html#transaction-control), [SQLite transactions](https://sqlite.org/lang_transaction.html), [application_id pragma](https://sqlite.org/pragma.html#pragma_application_id) and [WAL tradeoffs](https://sqlite.org/wal.html). Implementation is independently authored.

## Phase 1C additive evolution (current)

Phase 1B is accepted via PR #13; Phase 1C implementation/synthetic verification is authorized. Earlier limitations above describe the historical v1 foundation. See [engine design](STEAM-ENGINE.md) for current behavior and [manual import](MANUAL-IMPORT.md). No live application or deployment qualification is implied.

Migration v2 preserves all v1 statements/checksums and adds field evidence, snapshots, memberships, jobs, provider budgets, schedules and health. No speculative pricing/UI/auth tables. Field evidence retains time/source/scope/reference, uncertainty and equal-time conflicts; old known values backfill with unknown exact time. Ordered SQL backfills run inside the same migration transaction and also safely reconstruct schema on an empty reference database. Upgrade tests construct a frozen released-v1 schema directly with synthetic rows/notes/assignments/consent before using the current runner.

Engine snapshot commits combine shared metadata/private metrics/membership/job completion. Existing local put_games/put_library use the same evidence helpers but remain trusted primitives; coordinated imports must use Snapshots/Jobs. Row observation time is never a substitute for per-field freshness. No automatic ownership or annotation deletion. Provider job scopes require newly explicit exact consent rather than widening old steam.library grants.

Additional tables: game_evidence PK(appid,field); library_evidence PK(profile_id,appid,field), FK to library; snapshots UUID/profile/scope/source/time/outcome/digest/count, unique profile+digest; memberships PK(profile_id,appid,scope), FK library/snapshot with present/not_observed/local state. sync_jobs references principal/profile with active-scope unique index and fenced leases; sync_health PK(profile_id,scope) separates last attempt/success/outcome; sync_schedules PK(principal,profile_id,scope) persists due/cadence; provider_budget has a provider-wide next eligible attempt. Personal query authorization and connection/transaction/durability rules remain in force. Operational details and limits are in STEAM-ENGINE.md.

## Phase 1C correction migration v3

Both published v1/v2 statement tuples and checksums are preserved; use explicit `db migrate` after a consistent backup. v3 adds profile_games/profile_game_evidence, snapshot_items/scope_heads, membership conflict flags, last_complete health, authorization revisions/triggers and job/schedule stamps. Private snapshot metadata moves into the attributable profile. Private legacy cells are retained in private_metadata_quarantine (trusted local recovery only, no application reader), then removed from shared game values/evidence. Unattributable private cells are not guessed onto profiles. Independent public facts remain. Identity placeholders use fixed epoch/identity to mean unknown; no private synchronization timestamp is published globally.

v2 did not retain full historical item sets or overwritten metadata. Its best-known owned complete time barriers are migrated as conflicted heads; available positive membership references are retained, with uncertainty. Strictly newer comparable complete evidence establishes a qualified new head. Old pending/running jobs become cancelled, old schedules are removed, and new stamps must be established explicitly. Terminal jobs, cooldowns, inventory, metrics, annotations and snapshots survive. last_complete is initially unknown for legacy health. All schema, relocation, quarantine and invalidation statements share the migration transaction; injected failure verifies complete rollback. No automatic migration/reset or down-migration. Restore a consistent pre-v3 backup and corresponding v2 application to roll back; do not open a v3 file with old code.

## Phase 2A additive authentication v4

Current authorized scope supersedes the historical no-authentication statement at the start of this document. v1–v3 remain immutable. v4 adds auth_state, passwords, auth_tokens, sessions, browser_csrf, auth_throttle, hash_slots and security_events. Session triggers invalidate credentials' sessions on user updates, password update/delete and assignment changes; prior authorization revision triggers are preserved.

Migration starts all databases with `initialized=0`, `onboarding=0`, no credentials and no default login. Legacy identities/roles/assignments/consent/library/notes survive. Explicit trusted bootstrap creates a new administrator or trusted recovery deliberately activates an existing enabled administrator; no silent legacy activation. Password/token/session digests are private host data, never profile exports. Host provisioning remains trusted infrastructure, never caller-controlled network impersonation.

SQLite write transactions serialize bootstrap consumption, activation, last-enabled-credentialed-admin protection and account/assignment mutations with persisted session/admin/recent checks inside the transaction. Independent database connections share throttles, hashing slots and revocations across restarts. Two 120-second hash leases recover abandoned reservations; ordinary server starts do not initialize/migrate or alter business records.

Tests cover fresh initialization, released-v3 upgrade with real legacy data, migration rollback, concurrent bootstrap/admin changes, expiry and independent-connection revocation. No production backup/restore or power-loss qualification is claimed. Keep a consistent protected backup before explicit migration; rollback requires a matching v3 application/backup pair, not in-place down-migration. Full session-safe restore and privacy purge remain later gates. Parameters/evidence: [Phase 2A record](PHASE-2A-IMPLEMENTATION.md).


## Phase 2A.3 correction v5

Published v1–v4 statements/checksums are preserved exactly. v5 adds the activation-identity-update invalidation trigger and withdraws existing pending activation tokens whose original authority cannot be reconstructed; enabled credentialless accounts require explicit administrator reissue. Bootstrap tokens, identities, passwords, sessions, assignments, consent, inventory and annotations are retained. A bounded repair converts only known browser-written local.profile consent timestamps from numeric epoch text to valid UTC ISO strings (SQLite milliseconds); no provider consent is added or reinterpreted. Other consent timestamps/provenance are untouched. Test coverage includes released-v4 upgrade and mid-v5 failure rollback retaining invitation state.

Login uses existing authorization_revisions rather than adding a speculative session column: capture identity revision before hashing, compare it plus password/enable state under BEGIN IMMEDIATE before issuing a session. Administrative updates before that lock reject the in-flight login; updates after issuance revoke its session. Atomic activation/admin ordering uses the same writer lock. Normal profile creation uses validated Consent/SteamID values and explicit owner confirmation. Backup before explicit migrate; rollback requires a matching v4 application/consistent backup, never an in-place downgrade. Production session-safe restore remains unqualified.

## Phase 2B additive v6 checkpoint

Explicit migration adds public_fields (AppID, locale/region, field, canonical value, source, observed, conflict), game_enrichment nullable query projections/review scope, shared achievement_definitions, private achievement_progress/status/attempts, fenced enrichment_jobs and scoped enrichment_health. Existing ownership, evidence, consent, sessions and annotations remain intact. Tests freeze accepted v1–v5 checksums, migrate a v5 file, preserve notes/nulls and roll back failed v6 DDL atomically. No normal startup migration. v6 is a development checkpoint, not a personal/production data authorization.

For an explicitly selected **synthetic** v5 installation, use the existing installed CLI with its non-secret config: `./.venv/bin/steamcompass --config SETTINGS db migrate`. Review a consistent v5 backup first; rollback uses the matching v5 app/backup pair, never downgrade v6 in place. The isolated demo always initializes/removes its own temporary database.

Licensed report cache is `<database-stem>.licensed-cache/reports.sqlite3` alongside the selected DB; it contains no profile IDs, Steam IDs, notes, accounts or credentials. It is not part of the normative personal DB migration catalog. Browsing attaches only an existing cache in SQLite read-only mode and joins by authorized library AppID. Missing/corrupt cache yields unknown evidence. Staging uses a protected temporary subdirectory, process lock, 8 MiB SQLite page cache, page-count storage cap, 1,000-record transactions and atomic generation swap. Existing readers finish on their old inode. Checksum, invalid input, interrupted staging or failed publication retain the prior generation; directory-fsync failure restores the prior inode. Unexpected I/O errors remain errors. Real data acquisition/normalization remains gated.

## Qualification scope audit, 2026-12-01

No migration7: the persisted numeric review scope already says purchase_type0, which the verified official contract identifies as Steam purchases only. Human all-purchase descriptions were wrong; the request/identity were not. Preserve all v1–v6 definitions/checksums and source rows. Review read projections/filter/sort/cache now require the exact qualified recorded scope; mismatched aggregates remain stored and unavailable, other metadata unaffected. A live comparison is aggregate qualification evidence, never a default-scope application write. Qualification staging is disposable and separate from the personal DB/licensed app cache; no real import or activation occurred.


## Licensed compatibility generation schema2

See [normalization checkpoint](PHASE-2B-NORMALIZATION.md) and [licensed-cache contracts/method](PROTONDB-LICENSED-CACHE.md). Personal migrations v1–v6 are unchanged. Shared strict typed streaming validation and context-only questionnaire field evidence are implemented; ordinary real-cache reads and provider transports stay closed. All screenshots/tests use authored synthetic data. Preserve final Phase2B HOLD and require separate schema/outcome/license/activation review.

## Phase 3A additive v7/v8 (synthetic development)

v1–v6 remain immutable. Explicit migration v7 adds profile-local Wishlist records without library/game foreign keys, source membership and authoritative source heads; no private name/AppID is promoted to shared metadata. Personal annotations survive membership withdrawal. v8 adds encrypted provider credentials, slot/provider/version/key identity, revocation revisions and installation-bound key verification. Master keys remain in separately protected files, never SQLite. Normal startup does not migrate. Upgrade from released v6 and failed-v7 rollback are tested. Review a consistent synthetic backup first; rollback requires matching v6 application/database backup, never in-place downgrade. Full production backup/restore remains SEC-09. Rotation/recovery details: [Phase 3 record](PHASE-3-IMPLEMENTATION.md).

## Phase 3 pricing/alerts development v9–v12

Additional explicit migrations add mapping identity/conflict revision, normalized offer observations, separate current retrieval membership, broad historical-low scope and last-attempt/last-success health. Private Wishlist targets/names/notes remain separate from shared market facts. Rule state, durable event identity, per-user read state, optional outbox intent, private job participants/revision stamps, provider-wide budgets and schedule stamps use the existing SQLite transaction/lease architecture. Notification destination configuration stores a private digest and authorization metadata; credentials stay in the vault/file sources. v12 preserves each profile's lowest comparable US/USD unconditional Steam/base-game observation independently of30d detailed observation retention; mapping changes do not carry that summary into a different edition.

All released v1–v6 statement checksums remain exact. Normal requests/startup never migrate. These are synthetic development migrations; production upgrade/backup/restore and full v1 acceptance remain outstanding. [Phase3 record](PHASE-3-IMPLEMENTATION.md) documents current tests, failed checks/corrections and remaining gates.
