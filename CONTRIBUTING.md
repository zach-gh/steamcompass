# Contributing

Current authorization: bounded Phase 3 engineering accepted and PR #17 merged at `fb07de249ce33aa04a713d767cff254e54f1a781` (reviewed head `18695af51eed26a8f87e6f8a5a7ed9d43bd7866a`). Phase 4 implementation, synthetic verification and public documentation/source/terms research are explicitly authorized. See [Phase 4 implementation](docs/PHASE-4-IMPLEMENTATION.md). Actual provider requests/archive acquisitions, real credentials/personal access, correspondence/delivery, operational activation and deployment remain separately gated. No merge or Phase 5. Historical evidence and all outstanding v1 requirements remain in force.

SteamCompass is currently at the Phase 4 synthetic implementation and provider qualification checkpoint. Please discuss proposed features or fixes before submitting substantial implementation.

- Read AGENTS.md and the planning documents; keep changes focused.
- Use a feature branch and a pull request with rationale, scope, validation and limitations.
- Use synthetic data and mocked external providers; never include personal libraries, credentials or private configuration.
- Respect third-party terms and licenses; identify the provenance of any imported assets or data.
- Do not copy Steam Library Matrix code or assets into this project.
- Run the documented lint, type, unit and relevant integration checks. Report tests actually run and their results.
- Do not modify production systems or release artifacts without maintainer approval.

Use the [developer workflow](docs/DEVELOPMENT.md) for setup and CI checks. Keep the same local project folder across development phases. Subsequent work packages require explicit authorization.
