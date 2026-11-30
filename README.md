<p align="center">
  <img src="docs/assets/steamcompass.svg" alt="SteamCompass compass emblem" width="128" height="128">
</p>

<h1 align="center">SteamCompass</h1>

<p align="center"><strong>Know what you own. Know what runs. Know what to play.</strong></p>

SteamCompass is a planned self-hosted gaming library intelligence dashboard for Steam, focused on Linux and Steam Deck compatibility, backlog management, personalized game recommendations, wishlist price monitoring, and deal alerts.

## Project status

Phase 1B — database and persistence foundation, explicitly authorized after Phase 1A acceptance and merged PR #12. Includes explicit SQLite lifecycle/migrations and internal profile-scoped persistence alongside the package, configuration, CLI and minimal health endpoint. Product features below remain planned. Provider adapters, authentication and deployment remain deferred. Phase 1C and later work, real accounts/credentials, live provider requests and deployment require separate authorization.

## Development

See [developer workflow](docs/DEVELOPMENT.md) and the [Phase 1B implementation record](docs/PHASE-1B-IMPLEMENTATION.md) for installation, checks, evidence and limitations. Keep the same local project folder across phases.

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
