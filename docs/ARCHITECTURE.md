# Architecture — proposal, not implementation authorization

## Design

A single self-hosted application with a responsive browser UI, local SQLite and bounded background synchronization. Proposed components: Python 3.12+, FastAPI, Jinja2/HTMX, HTTPX, Typer, TOML, pytest, Ruff, Docker Compose; choose exact versions and locking strategy after feasibility review. No mandatory Node build pipeline, Redis, PostgreSQL or AI runtime.

Browser / CLI → application services → SQLite; a scheduled worker calls isolated providers and records observations, health and alert events. Use a single-writer coordination strategy or appropriately transactional SQLite access; prevent overlapping refresh jobs. Keep the live DB on local storage, not network shares or continuously synced folders.

## Domain and data model

- Game (Steam AppID); provider metadata and compatibility observations with provenance and timestamps.
- Profile and ownership/playtime; local backlog status, tags, saved filters and overrides independent of remote data.
- Device profile and suitability rationale; personal observations take precedence for that device without overwriting community data.
- Wishlist membership, targets, offers, price observations (integer minor units, ISO currency, region, retailer, edition, activation/DRM).
- Provider sync runs, checkpoints, health, alert rules and deduplicated notification outbox.

Maintain migrations, data constraints and backup/restore verification. Reconcile removals only after an authoritative successful snapshot and an explicit reconciliation policy.

## Providers and scheduling

Official Steam API for accessible owned-games data. Investigate wishlist, store metadata and Deck compatibility endpoints; evaluate ProtonDB reports/exports and access terms. Compare authorized pricing providers and obtain necessary approvals before distribution. Never assume undocumented endpoints are stable. Use synthetic fixtures, schema validation, throttling, bounded retries and stale-data indicators.

Proposed starting cadences: owned games 12h, wishlist/prices 4h, compatibility 24h, metadata 7 days; adapt to provider terms and user settings. Refresh independently and retain last-known-good records.

## Deployment and security

Docker Compose with persistent local data; optional native Linux service later. Run non-root, minimize mounts and permissions, bind to loopback by default; explicit authenticated LAN access with TLS or a trusted reverse proxy. No public exposure by default. Use protected secret files or environment injection; never log or return secrets. Provide local consistent backup and documented restore. Standard GitHub-hosted CI only.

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
