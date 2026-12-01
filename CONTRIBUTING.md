# Contributing

Phase update: accepted Phase 1C / merged PR #14; Phase 2A authentication and limited synthetic visual review authorized. No production release, live providers, personal records or LAN/public deployment. Visual approval required before 2A.3. See [Phase 2A evidence](docs/PHASE-2A-IMPLEMENTATION.md).

SteamCompass is currently in Phase 1C synthetic engine development. Please discuss proposed features or fixes before submitting substantial implementation.

- Read AGENTS.md and the planning documents; keep changes focused.
- Use a feature branch and a pull request with rationale, scope, validation and limitations.
- Use synthetic data and mocked external providers; never include personal libraries, credentials or private configuration.
- Respect third-party terms and licenses; identify the provenance of any imported assets or data.
- Do not copy Steam Library Matrix code or assets into this project.
- Run the documented lint, type, unit and relevant integration checks. Report tests actually run and their results.
- Do not modify production systems or release artifacts without maintainer approval.

Use the [developer workflow](docs/DEVELOPMENT.md) for setup and CI checks. Keep the same local project folder across development phases. Subsequent work packages require explicit authorization.
