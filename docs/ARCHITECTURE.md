# Architecture — approved stack and operating direction; detailed design draft

Current authority: Phase 1C accepted and PR #14 merged (`2c69543`); Phase 2A.1 authentication/protected onboarding and limited 2A.2 synthetic design sample explicitly authorized. Stop for visual approval before 2A.3. Live providers, real credentials/account imports, deployment/LAN exposure and Phase 2B remain separately gated. See [Phase 2A record](PHASE-2A-IMPLEMENTATION.md).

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
