# Security policy

Current authorization: bounded Phase 3 engineering accepted and PR #17 merged at `fb07de249ce33aa04a713d767cff254e54f1a781` (reviewed head `18695af51eed26a8f87e6f8a5a7ed9d43bd7866a`). Phase 4 implementation, synthetic verification and public documentation/source/terms research are explicitly authorized. See [Phase 4 implementation](docs/PHASE-4-IMPLEMENTATION.md). Actual provider requests/archive acquisitions, real credentials/personal access, correspondence/delivery, operational activation and deployment remain separately gated. No merge or Phase 5. Historical evidence and all outstanding v1 requirements remain in force.

SteamCompass has an authenticated synthetic development foundation and no supported releases or production deployment. The local health endpoint, non-secret CLI/configuration and internal database/scope boundaries are implemented; full security acceptance is outstanding.

## Reporting

If GitHub private vulnerability reporting is available, use the repository Security tab to report a suspected vulnerability privately. If unavailable, do not publish exploit details, credentials or personal information in a public issue; request a private reporting channel from the maintainer using a non-sensitive issue.

## Intended security posture

Read-only interaction with Steam, local data by default, least-privilege deployment, protected credentials, redacted logs, no mandatory external AI service and no automatic purchases. Bind to loopback by default; explicitly configured LAN access requires appropriate authentication and transport security. Public exposure is not supported by default.

Use hosted CI only, synthetic test data, restricted workflow permissions and reviewed dependencies. Never commit real credentials or personal gaming data. See the accepted [Security, Authentication and Privacy Specification](docs/SECURITY-PRIVACY.md) for the detailed threat model, controls and acceptance tests. Supported versions and disclosure procedures will be finalized before release. See the [Phase 1C implementation record](docs/PHASE-1C-IMPLEMENTATION.md) for the limited controls actually tested; no full SEC acceptance row is claimed complete.
