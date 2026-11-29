# Architecture — approved stack and operating direction; detailed design draft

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

Official Steam API for accessible owned-games data. Investigate wishlist, store metadata and Deck compatibility endpoints; evaluate ProtonDB reports/exports and access terms. Evaluate Steam and authorized Steam-key retailers; obtain necessary provider approvals before distribution. No required paid API or subscription. Never assume undocumented endpoints are stable. Use synthetic fixtures, schema validation, throttling, bounded retries and stale-data indicators.

Proposed starting cadences: owned games 12h, wishlist/prices 4h, compatibility 24h, metadata 7 days; adapt to provider terms and user settings. Refresh independently and retain last-known-good records. Support configurable unattended scheduling, persistent in-app notifications, and optional ntfy delivery; local notification functionality must not depend on ntfy.

## Deployment and security

Docker Compose on an always-on Linux host with persistent local data, portable to Unraid; optional native Linux service later. Personal deployment details belong in private configuration, not public documentation. Run non-root, minimize mounts and permissions, bind to loopback by default; explicit authenticated LAN access with TLS or a trusted reverse proxy. No public exposure by default. Use protected secret files or environment injection; never log or return secrets. Provide local consistent backup and documented restore. Standard GitHub-hosted CI only.

The proposed [security and privacy specification](SECURITY-PRIVACY.md) details bootstrap, local accounts, profile authorization, secrets, network boundaries, backups and retention; implementation and exact defaults await maintainer approval.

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
