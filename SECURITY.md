# Security policy

Phase update: accepted Phase 1C / merged PR #14; Phase 2A authentication and limited synthetic visual review authorized. No production release, live providers, personal records or LAN/public deployment. Visual approval required before 2A.3. See [Phase 2A evidence](docs/PHASE-2A-IMPLEMENTATION.md).

SteamCompass has a Phase 1C development foundation and no supported releases or production deployment. The local health endpoint, non-secret CLI/configuration and internal database/scope boundaries are implemented; full security acceptance is outstanding.

## Reporting

If GitHub private vulnerability reporting is available, use the repository Security tab to report a suspected vulnerability privately. If unavailable, do not publish exploit details, credentials or personal information in a public issue; request a private reporting channel from the maintainer using a non-sensitive issue.

## Intended security posture

Read-only interaction with Steam, local data by default, least-privilege deployment, protected credentials, redacted logs, no mandatory external AI service and no automatic purchases. Bind to loopback by default; explicitly configured LAN access requires appropriate authentication and transport security. Public exposure is not supported by default.

Use hosted CI only, synthetic test data, restricted workflow permissions and reviewed dependencies. Never commit real credentials or personal gaming data. See the accepted [Security, Authentication and Privacy Specification](docs/SECURITY-PRIVACY.md) for the detailed threat model, controls and acceptance tests. Supported versions and disclosure procedures will be finalized before release. See the [Phase 1C implementation record](docs/PHASE-1C-IMPLEMENTATION.md) for the limited controls actually tested; no full SEC acceptance row is claimed complete.
