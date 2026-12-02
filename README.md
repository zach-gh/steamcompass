<p align="center">
  <img src="docs/assets/steamcompass.svg" alt="SteamCompass compass emblem" width="128" height="128">
</p>

<h1 align="center">SteamCompass</h1>

<p align="center"><strong>Know what you own. Know what runs. Know what to play.</strong></p>

SteamCompass is a planned self-hosted gaming library intelligence dashboard for Steam, focused on Linux and Steam Deck compatibility, backlog management, personalized game recommendations, wishlist price monitoring, and deal alerts.

## Project status

Phase 2A accepted and [PR #15](https://github.com/zach-gh/steamcompass/pull/15) merged. Phase 2B adds a synthetic authenticated Library grid/table, scoped details/notes, normalized enrichment contracts and separately staged local compatibility evidence. Preserve the approved visual direction. See [Phase 2B implementation/evidence](docs/PHASE-2B-IMPLEMENTATION.md) and the [provider qualification proposal](docs/PHASE-2B-PROVIDER-QUALIFICATION.md). Final bounded Phase 2B engineering review is recorded in [scope/evidence](docs/PHASE-2B-FINAL.md); [outstanding v1 requirements](docs/OUTSTANDING-REQUIREMENTS.md) remain explicit. Authorized bounded anonymous review qualification completed; both pinned archives completed bounded qualification with explicit oversized exclusions; partial normalization and importer integration are implemented; semantic interpretation, operational real-cache activation and final acceptance remain gated. See [qualification results](docs/PHASE-2B-QUALIFICATION-RESULTS.md) and the [diagnostic continuation](docs/PHASE-2B-B-CONTINUATION.md) and [bounded quarantine qualification](docs/PHASE-2B-B-QUARANTINE.md) and [normalization/importer checkpoint](docs/PHASE-2B-NORMALIZATION.md). No application provider activation, personal data, production qualification, deployment or Phase 3 is implied.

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
