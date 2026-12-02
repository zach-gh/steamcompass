# Security policy

Current authorization: Phase 2B bounded engineering accepted and PR #16 merged at `907e2a5b5320c62af59854f33ac6d91809655fe3`. Phase 3 synthetic implementation, verification and public documentation/source/terms research are explicitly authorized. See [Phase 3 implementation](docs/PHASE-3-IMPLEMENTATION.md). Actual provider operations, real credentials/personal access, external notification delivery, operational activation, deployment and Phase 4 remain separately gated.

SteamCompass has an authenticated synthetic development foundation and no supported releases or production deployment. The local health endpoint, non-secret CLI/configuration and internal database/scope boundaries are implemented; full security acceptance is outstanding.

## Reporting

If GitHub private vulnerability reporting is available, use the repository Security tab to report a suspected vulnerability privately. If unavailable, do not publish exploit details, credentials or personal information in a public issue; request a private reporting channel from the maintainer using a non-sensitive issue.

## Intended security posture

Read-only interaction with Steam, local data by default, least-privilege deployment, protected credentials, redacted logs, no mandatory external AI service and no automatic purchases. Bind to loopback by default; explicitly configured LAN access requires appropriate authentication and transport security. Public exposure is not supported by default.

Use hosted CI only, synthetic test data, restricted workflow permissions and reviewed dependencies. Never commit real credentials or personal gaming data. See the accepted [Security, Authentication and Privacy Specification](docs/SECURITY-PRIVACY.md) for the detailed threat model, controls and acceptance tests. Supported versions and disclosure procedures will be finalized before release. See the [Phase 1C implementation record](docs/PHASE-1C-IMPLEMENTATION.md) for the limited controls actually tested; no full SEC acceptance row is claimed complete.
