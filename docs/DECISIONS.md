# Decision log

## D-001 — Name and repository (accepted, 2026-11-29)

SteamCompass; public independent repository, MIT license. Preserve notices for any separately approved third-party dependencies. Do not use Valve branding in a way that implies affiliation.

## D-002 — Independent development (accepted, 2026-11-29)

Build from scratch. Steam Library Matrix must not be cloned, forked, imported or used as the implementation foundation. Independently implement the required behavior using appropriate public documentation and permitted dependencies.

## D-003 — Planning gate (accepted, 2026-11-29)

Establish project documentation first. Application coding and deployment are not authorized by repository initialization.

## D-004 — Stack (proposed)

Python, FastAPI, Jinja2/HTMX, SQLite, TOML and Docker; modular provider adapters. Confirm feasibility and maintainer approval before implementation.

## D-005 — Deployment and CI (proposed)

Always-on Linux host for initial use, portable container deployment, local SQLite and standard GitHub-hosted CI only. Do not attach personal self-hosted runners to this public project. No deployment automation yet.

## D-006 — External integrations (open)

Verify access, privacy, API terms, data licenses, rate limits and fallback behavior for each provider before adopting it. Pricing scope and notification mechanism remain undecided.

## D-007 — Product feature direction (accepted in principle, 2026-11-29)

The original fourteen-feature set is the intended product scope: inventory, playtime, backlog, ProtonDB, Deck compatibility, artwork, wishlist, current and historical pricing, multiplayer classification, reviews, achievements, completion-time estimates and hardware-specific observations. Data access, terms, exact acceptance criteria and release priority remain open. This does not authorize coding.

## D-008 — Visual direction (accepted, 2026-11-29)

A polished, modern, dark-mode gaming dashboard with a purpose-built gaming-library feel, not an administration interface. See UI-DESIGN.md for proposed interaction and visual details, which remain subject to review.

New entries should record date, status, rationale, alternatives and consequences. Supersede rather than silently erase accepted decisions.
