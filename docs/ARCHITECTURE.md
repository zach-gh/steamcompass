# Architecture — approved stack and operating direction; detailed design draft

Current actual R-1 checkpoint: maintainer accepts `034e805` SC-5-04/05 finite-execution closure. Its separately authorized R-1 completed two anonymous aggregate requests/zero retries; authority permanently spent. Fourteen additional approved Mojito read-only commands completed. Conventional Engine/operator-only sudo/nonroot containers and signed APT Compose5 are accepted architecture/version choices only. See [actual results and remaining gates](PHASE-5-R1-RESULTS.md). Preserve1179 prior cases/v1-v21/locks/contracts/historical evidence/security dispositions/E-3/E-6. S-1/A-1/C-1 remain separately gated; no provider activation, host modification/deployment, PR/merge/release. Full production/security/v1 HOLD.

See [v1.0 acceptance specification](V1-ACCEPTANCE-SPEC.md) for accepted consolidated data contracts, performance budgets, phase boundaries and verification requirements.

## Design

A single self-hosted application with a responsive browser UI, local SQLite and bounded background synchronization. Approved components: Python, FastAPI, Jinja2/HTMX, SQLite, TOML and Docker Compose. Proposed supporting tools: Python 3.12+ baseline, HTTPX, Typer, pytest and Ruff; choose exact versions and locking strategy after feasibility review. No mandatory Node build pipeline, Redis, PostgreSQL or AI runtime.

Browser / CLI → application services → SQLite; a scheduled worker calls isolated providers and records observations, health and alert events. Use a single-writer coordination strategy or appropriately transactional SQLite access; prevent overlapping refresh jobs. Keep the live DB on local storage, not network shares or continuously synced folders.

## Domain and data model

- Game (Steam AppID); provider metadata and compatibility observations with provenance and timestamps.
- Multiple Steam profiles from inception, with profile-scoped ownership, playtime, achievements, wishlist, local backlog, tags, saved filters, overrides, and notification preferences. Shared game metadata is not duplicated per profile. Model application authentication and access separately from Steam profile identity; enforce authorization server-side.
- Device profile and suitability rationale; personal observations take precedence for that device without overwriting community data.
- Wishlist membership, targets, offers, price observations (integer minor units, ISO currency, region, retailer, edition, activation/DRM).
- Provider sync runs, checkpoints, health, alert rules and deduplicated notification outbox.

Maintain migrations, data constraints and backup/restore verification. Reconcile removals only after an authoritative successful snapshot and an explicit reconciliation policy.

## Providers and scheduling

Official Steam API for accessible owned-games data; limited live ownership, recent activity and replacement reviews checks passed. Use IUserReviewsService/GetAppReviews, not deprecated appreviews. Wishlist, store metadata and Deck compatibility remain conditional; ProtonDB archive/prefix passed, full characterization pending. ITAD selected under D-010; limited authenticated mapping, price and low checks passed. Obtain necessary provider permissions before activation or distribution. No required paid API or subscription. Never assume undocumented endpoints are stable. Use synthetic fixtures, schema validation, throttling, bounded retries and stale-data indicators.

Proposed starting cadences: owned games 12h, wishlist/prices 4h, compatibility 24h, metadata 7 days; adapt to provider terms and user settings. Refresh independently and retain last-known-good records. Support configurable unattended scheduling, persistent in-app notifications, and optional ntfy delivery; local notification functionality must not depend on ntfy.

## Deployment and security

Docker Compose on an always-on Linux host with persistent local data, portable to Unraid; optional native Linux service later. Personal deployment details belong in private configuration, not public documentation. Run non-root, minimize mounts and permissions, bind to loopback by default; explicit authenticated LAN access with TLS or a trusted reverse proxy. No public exposure by default. Use protected secret files or environment injection; never log or return secrets. Provide local consistent backup and documented restore. Standard GitHub-hosted CI only.

The accepted [security and privacy specification](SECURITY-PRIVACY.md) governs bootstrap, local accounts, profile authorization, secrets, network boundaries, backups and retention; implementation still requires authorization. Exact operational tunings remain subject to review.

## Proposed source layout

    src/steamcompass/
        cli.py
        web.py
        config.py
        database.py
        sync.py
        recommendations.py
        providers/
        templates/
        static/
    tests/
    docs/

Exact structure may evolve through approved decisions. Keep API contracts and external data licenses documented.

## Phase 2B synthetic checkpoint

`library.py` owns bounded authenticated projections/context; `enrichment.py` validates comparable public observations and exact-consent private achievement writes; `enrichment_provider.py` has mock-only documented contracts; `enrichment_jobs.py` handles explicit on-demand requests, fences, cache cadence and the shared Steam cooldown. Separate `community.py` imports approved synthetic archives and reads aggregate evidence without provider traffic. Templates call no adapter. Shared public data never supplies a private profile's notes/activity/name, and no arbitrary catalog/detail endpoint is exposed outside library membership.

Licensed report generations remain separate from the personal database; browser joins are read-only. Normalized data carries source/scope/time/conflict, failed refresh health stays separate from last success. Provider activation and real historical normalization are HOLD; see PHASE-2B-PROVIDER-QUALIFICATION.md. This is not a complete live enrichment scheduler or production licensed-cache service.

## Phase4 local intelligence

`backlog.py` owns validated private preferences/searches/statistics, `devices.py` owns explicit profile-local device and host relationships, `recommendations.py` ranks an authorized bounded snapshot and selects uniformly from the entire eligible population. Batched SQL/projections avoid per-candidate provider calls; only a paginated result is rendered. `estimates.py` is a mock-only conditional adapter and shared synthetic estimate boundary. `compatibility_alerts.py` uses the existing persistent event/read/outbox architecture and explicit opt-in; no competing center or background service is created. Report caches remain separate read-only generations; context-only real outcomes remain unqualified and ordinary real selection remains refused. No new dependency or queue/cache/database service.

Current restricted derivative is schema5 with independent before-insertion source/canonical authority and fixed generation/question reports. Actual technical/bounded qualitative qualification is accepted, while ordinary real-cache selection is still refused. Version-selected devices match exactly; otherwise variant-scoped versions pool conservatively. Exact OS release/model/driver and handheld conclusions are not inferred. No schema/migration/dependency or semantic contract changed during final presentation review.

## Accepted Mojito runtime direction

Conventional Engine under operator-only sudo administration with nonroot application containers; no interactive-account Docker group, TCP Engine API or mounted Docker socket. Supported functionally compatible Compose successors to v2 are permitted; official signed APT Compose5 is accepted for the proposed Mojito architecture. [Actual prerequisites and remaining finite installation gates](PHASE-5-MOJITO-DOCKER-PROPOSAL.md) are distinct from deployment approval; effective isolation/ownership/resources/networking/HTTPS and Unraid portability are unchanged.
