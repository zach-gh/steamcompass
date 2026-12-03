# Contributing

Current authorization: Phase 2B bounded engineering accepted and PR #16 merged at `907e2a5b5320c62af59854f33ac6d91809655fe3`. Phase 3 synthetic implementation, verification and public documentation/source/terms research are explicitly authorized. See [Phase 3 implementation](docs/PHASE-3-IMPLEMENTATION.md). Actual provider operations, real credentials/personal access, external notification delivery, operational activation, deployment and Phase 4 remain separately gated.

SteamCompass is currently in Phase 3 synthetic Wishlist, pricing and alerts development. Please discuss proposed features or fixes before submitting substantial implementation.

- Read AGENTS.md and the planning documents; keep changes focused.
- Use a feature branch and a pull request with rationale, scope, validation and limitations.
- Use synthetic data and mocked external providers; never include personal libraries, credentials or private configuration.
- Respect third-party terms and licenses; identify the provenance of any imported assets or data.
- Do not copy Steam Library Matrix code or assets into this project.
- Run the documented lint, type, unit and relevant integration checks. Report tests actually run and their results.
- Do not modify production systems or release artifacts without maintainer approval.

Use the [developer workflow](docs/DEVELOPMENT.md) for setup and CI checks. Keep the same local project folder across development phases. Subsequent work packages require explicit authorization.
