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

New entries should record date, status, rationale, alternatives and consequences. Supersede rather than silently erase accepted decisions.
