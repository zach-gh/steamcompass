<p align="center">
  <img src="docs/assets/steamcompass.svg" alt="SteamCompass compass emblem" width="128" height="128">
</p>

<h1 align="center">SteamCompass</h1>

<p align="center"><strong>Know what you own. Know what runs. Know what to play.</strong></p>

SteamCompass is a planned self-hosted gaming library intelligence dashboard for Steam, focused on Linux and Steam Deck compatibility, backlog management, personalized game recommendations, wishlist price monitoring, and deal alerts.

## Project status

Current finite-reader/NC-1 checkpoint: the ephemeral licensed-reader mechanism is implemented and qualified only with authored schema5 derivatives; ordinary real-cache selection remains disabled. All1,179 prior test identities are preserved, with74 added regressions and1,253 passing cases on Python3.12/3.13/3.14. Actual NC-1 passed exact no-start dockerd validation but stopped before configuration publication on a volatile bridge-timer comparison; original masks remain intact, and no retry/startup occurred. See [implementation and stopped NC-1 evidence](docs/PHASE-5-FINITE-READER-NC1.md) and [unapproved first-start decision/release gates](docs/PHASE-5-FIRST-START-AND-GATES.md). Actual G1 remains unchanged/unselected, no new-reader access or mount. Mandatory pricing, production/security and public v1 remain HOLD. Independent review is required before further actual operations.

## Phase 5 engineering checkpoint

[Implementation and measured evidence](docs/PHASE-5-IMPLEMENTATION.md) · [Release-readiness register](docs/PHASE-5-RELEASE-READINESS.md) · [Operator guide](docs/PHASE-5-OPERATIONS.md) · [Provider qualification proposals](docs/PHASE-5-PROVIDER-QUALIFICATION.md) · [Mojito prerequisite findings and plan](docs/PHASE-5-MOJITO-DEPLOYMENT.md). Actual provider activation, deployment and full v1 release remain gated.

## Development

See [developer workflow](docs/DEVELOPMENT.md) and the [Phase 1C implementation record](docs/PHASE-1C-IMPLEMENTATION.md) for installation, checks, evidence and limitations. Keep the same local project folder across phases.

## Planned capabilities

- Search and filter owned games, playtime, genres, multiplayer features and compatibility.
- Compare Linux desktop, Steam Deck and streaming suitability; retain personal compatibility notes.
- Manage a backlog and discover suitable games using explainable recommendations.
- Track wishlist prices, historical lows and personal targets; send optional alerts.
- Run unattended on a home server with a responsive browser dashboard and local data storage.

## Design direction

Independent, Linux-first, open source, self-hosted and read-only with respect to Steam accounts. The approved stack is Python, FastAPI, Jinja2/HTMX, SQLite, TOML and Docker Compose. The design supports multiple Steam profiles, unattended refresh, authorized Steam-key retailer pricing, in-app notifications and optional ntfy. Secure LAN operation is intended, without public exposure by default. No mandatory paid API, subscription or AI service is permitted for the core product. Provider feasibility and detailed design remain under review.

## Planning documents

- [v1.0 requirements and implementation acceptance specification](docs/V1-ACCEPTANCE-SPEC.md) — accepted release baseline
- [Requirements](docs/REQUIREMENTS.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Roadmap](docs/ROADMAP.md)
- [Decision log](docs/DECISIONS.md)
- [UI design brief](docs/UI-DESIGN.md)
- [Provider feasibility plan](docs/PROVIDER-FEASIBILITY.md)
- [Provider technical validation and integration contracts](docs/PROVIDER-TECHNICAL-VALIDATION.md)
- [Development instructions](AGENTS.md)
- [Contributing](CONTRIBUTING.md)
- [Security policy](SECURITY.md)
- [Security, authentication and privacy specification](docs/SECURITY-PRIVACY.md)

## License and affiliation

MIT licensed. SteamCompass is an independent project, not affiliated with or endorsed by Valve. Steam and Steam Deck are trademarks of Valve Corporation. Third-party data and services retain their own terms and licenses.
