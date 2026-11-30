# Steam library engine — synthetic Phase 1C scope

Phase 1C implements contracts and deterministic local processing only. Live application qualification is **pending separate authorization**. No existing keys, real profiles, provider responses or personal libraries were read. Original [Steam evidence](STEAM-AUTH-VALIDATION.md) remains a limited maintainer-run shape check, not acceptance of this adapter. No authentication/UI/deployment/Phase 2A work is authorized.

## Provider contract and dispatch gate

The adapter uses fixed HTTPS origin api.steampowered.com and GET IPlayerService/GetOwnedGames/v1/ or GetRecentlyPlayedGames/v1/. Service arguments are encoded as input_json; standard user key and format=json are separate parameters. Owned scope always supplies include_appinfo=true and explicit include_played_free_games (default false), never appids_filter. Recent scope supplies count (default 100, supported 1–100). Each canonical scope includes all relevant request parameters and requires its **exact** steam.<scope> consent; a legacy steam.library consent is not silently widened.

[Pydantic HTTPX2](https://github.com/pydantic/httpx2) 2.16.2 was already locked for tests; it is promoted to runtime without a version upgrade or a second HTTP client. Requests go through the low-level injectable transport, avoiding high-level HTTP request logging. No response/request object or provider exception escapes the adapter. Request repr is redacted; normalized results hide entry payloads. Credentials are provided only by injected synthetic sources, never file/env/CLI discovery. Raw HTTP objects, which necessarily contain authentication and identity for request construction, are private transport implementation details; trusted mock handlers inspect them only in synthetic tests. No raw bodies are persisted or diagnostic dumps offered.

SteamAdapter only dispatches with an explicitly injected MockTransport. Its default and live_adapter return disabled before credential access. GatedHTTPTransport also has a non-configurable unfulfilled gate: no environment variable, TOML enabled flag or CLI option authorizes a real dispatch. Behind that gate, transport construction fixes TLS verification on, environment proxy/config discovery off, one connection and no transport retries. Fixed destination/method allowlist; no redirect following, cookies/password/session or publisher-key access. Fake-backend tests inspect these settings without contacting Steam. Future live authorization must separately qualify actual TLS/network/logging behavior and wire the live path deliberately; no current production transport claim.

Connect/read/write timeout 3s, pool timeout 1s; request deadline 10s or the smaller remaining job budget. asyncio timeout bounds asynchronous dispatch/streaming and cancels its work; controlled-clock checks also reject late results. CPU parsing is bounded separately (16 MiB, 20k rows, depth 8, 500k structural tokens); late normalization is discarded rather than accepted as timely. Response requires HTTP 200, application/json, identity encoding, bounded valid Content-Length and matching bytes. Redirects/oversized/malformed/duplicate JSON keys, duplicate AppIDs, bool-as-int, negative/overflow metrics and malformed names/icons reject the response. Missing optional/null fields remain unknown; zero is observed. Unknown future fields are ignored within parsing limits. No HTML/scripts are evaluated.

Official sources reviewed: [IPlayerService](https://partner.steamgames.com/doc/webapi/IPlayerService), [Web API overview](https://partner.steamgames.com/doc/webapi_overview) and [terms](https://steamcommunity.com/dev/apiterms). Interface examples show the partner host; the overview distinguishes the public api.steampowered.com host from the publisher-only host. Implementation uses the public host only. Terms require confidentiality, requested user access and privacy disclosures; no claim that documentation retrieval fulfills per-installation consent or live enablement.

## Result interpretation

| Input / event | Classification and persistence |
|---|---|
| Valid records and matching count | complete **within requested visible scope**, never proof of all entitlements or account visibility |
| Valid records with absent/mismatched count | partial; positive observations allowed, no absence reconciliation |
| Explicit zero count and missing/empty games array | valid_empty; distinct from ambiguous empty; no deletion |
| Empty response object or empty games without explicit zero | ambiguous_empty; no data update |
| Missing wrapper, null/invalid array, malformed/duplicate/conflicting records | invalid_response; no data update |
| 401/403 | auth_or_permission_denied; no automatic retry |
| 429 | rate_limited; Retry-After respected |
| 408/selected 5xx or transport errors | transient_failure; bounded retry |
| Deadline or transport timeout | timeout; bounded retry |
| 404 / unsupported method scope | unsupported |
| Other statuses including redirects | invalid_response |
| Missing setup / closed gate | not_configured / disabled |
| Access/consent lost, expired claim, unexpected error | cancelled / interrupted / unknown_failure as applicable |

private_or_unavailable is represented in the common result vocabulary but not inferred from an empty Steam response. There is no validated contract distinguishing private profiles from every other unavailable state. Empty objects, absent wrapper, zero count and malformed documents are deliberately different.

Total/platform/recent counters remain independent nonnegative integers. Raw rtime_last_played remains unqualified integer evidence, including zero; no date/sentinel conversion. Minutes are the documented/planned interpretation, but field overlap, disconnected/platform totals, timestamp units/sentinels, free-title/entitlement/visibility coverage and private/error behavior require separately authorized application validation. Do not sum platform counters, infer completion or label all observed games paid purchases.

## Atomic snapshots and evidence

Migration v2 appends game_evidence/library_evidence, snapshots/memberships and synchronization coordination tables. v1 statements/checksum remain unchanged. Backfills use source/reference where known but NULL field time + uncertain=1 for pre-existing non-null values; row timestamps cannot reconstruct exact historical field freshness. Backfills also execute safely against an empty in-memory catalog reconstruction. Frozen released-v1 SQL plus independently authored synthetic rows builds the upgrade fixture without invoking the migration runner under test.

Each non-null field has source, observation time, scope and snapshot reference. Omitted/null fields preserve both value and original evidence; a numeric zero is a new observation. Unknown fields have no evidence row. A field with an older reference than the latest applicable snapshot is retained, not freshly confirmed. Snapshot outcomes describe the retrieval separately from per-field freshness. Newer observations replace older evidence; older values are ignored. Equal-time incompatible values retain the first accepted value, flag conflicted=1 and make the snapshot partial. Shared names/icons follow the same rules. Existing trusted local repository writes now use these helpers too.

Snapshots.apply revalidates normalized inputs outside the write lock, then rechecks profile access and exact Steam consent inside BEGIN IMMEDIATE. Worker claim/credential/config/gate checks are repeated through a guard. Shared metadata, private fields, snapshot, membership and successful/partial job outcome commit together. Failure after metadata, after membership or after job completion rolls everything back. Network requests/parsing occur outside write transactions. Notes remain separate and untouched. Identical normalized observation digests are idempotent (including row ordering); separate retrieval times/attempts remain legitimate history.

Memberships distinguish local manual imports, provider-present and not_observed in a later comparable complete snapshot; legacy rows without membership evidence remain last-known/uncertain. Owned complete/valid-empty snapshots may mark older exact-scope membership not_observed, never delete ownership or notes. Incompatible free-game scopes, partial/failed/ambiguous results do not reconcile absence. Recent observations can enrich already-known library rows and shared metadata, but never create confirmed ownership or reconcile inventory absence. Snapshot completeness never establishes license revocation.

## Jobs, scheduling, retry and health

Jobs have UUID, fixed provider, profile/scope, persisted user principal, pending/running/successful/partial/failed/cancelled/interrupted states, timestamps, attempts, eligibility, accumulated execution seconds, fence and lease. Submission requires a bound internal actor, persisted enabled role/assignment, exact consent, configured synthetic credential source and an explicit mock-execution gate. No caller-supplied role or implicit administrator elevation. Worker authority is the submitting user recorded in the database. No web route can mint it.

A partial unique index permits one active provider/profile/scope job across processes. Claims take the write lock and increment a fence; lease is 60s. Access/consent/config/credential/lease/fence checks repeat before dispatch, every retry and transactional completion. Revocation during external work discards its uncommitted result; it cannot undo an already-sent request. SQLite transaction order governs revocation versus an in-progress local commit. A stale worker cannot update data or finish a recovered/replacement job.

No recovery occurs merely on worker construction. Explicit recover marks only expired running leases interrupted and fences them off. Still-live claims remain untouched. Operator/scheduler may then submit new work; interrupted jobs are not blindly replayed. Actual subprocess-kill tests prove persisted claims survive and recovery waits for expiry; exception rollback tests are separate. No exactly-once network claim, power-loss guarantee or production restore qualification.

At most 3 dispatch attempts per job, 10s maximum per request and 30s accumulated request/normalization execution budget; lease checks additionally bound commit acceptance. Database contention remains bounded separately. Transient/timeouts/429 only retry, with base 2^attempt seconds capped at 60 and 0.75–1.25 jitter. No worker sleeps: persist next eligibility and return. Retry-After accepts nonnegative integer seconds or HTTP dates; long valid delays are **not shortened** to fit a run, and are deferred. A persistent provider-wide next_attempt enforces at least 1s between dispatch reservations and carries rate-limit/backoff delays across profiles, processes and manual/scheduled requests. This is conservative local throttling, not a verified quota entitlement. No automatic retry for auth/schema failures.

Schedules persist an explicit principal/profile/scope, cadence and due time; defaults owned/recent 12h, configurable integer hours 1–168. Missed ticks coalesce, rather than replaying every missed interval; submission shares active-job uniqueness with manual refresh. Tick is explicit, bounded to 100 due schedules and never starts a service. Last attempt and last successful retrieval are independent, with disabled/not_configured/stale/degraded/failed/healthy status and no library contents. Partial success is visibly degraded; last-known success survives failures. No scheduling or provider work starts on imports, config checks, process-health requests or ordinary startup.
