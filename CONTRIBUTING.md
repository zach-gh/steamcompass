# Contributing

Phase update: Phase 2A accepted / PR #15 merged. Phase 2B implementation, synthetic verification and public documentation/source/license research are authorized. Actual provider probes/datasets, personal credentials/accounts/imports, activation, deployment and Phase 3 remain gated. See [Phase 2B record](docs/PHASE-2B-IMPLEMENTATION.md) and [qualification proposal](docs/PHASE-2B-PROVIDER-QUALIFICATION.md).

SteamCompass is currently in Phase 2B synthetic Library and compatibility development. Please discuss proposed features or fixes before submitting substantial implementation.

- Read AGENTS.md and the planning documents; keep changes focused.
- Use a feature branch and a pull request with rationale, scope, validation and limitations.
- Use synthetic data and mocked external providers; never include personal libraries, credentials or private configuration.
- Respect third-party terms and licenses; identify the provenance of any imported assets or data.
- Do not copy Steam Library Matrix code or assets into this project.
- Run the documented lint, type, unit and relevant integration checks. Report tests actually run and their results.
- Do not modify production systems or release artifacts without maintainer approval.

Use the [developer workflow](docs/DEVELOPMENT.md) for setup and CI checks. Keep the same local project folder across development phases. Subsequent work packages require explicit authorization.
