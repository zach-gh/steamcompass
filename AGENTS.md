# SteamCompass development instructions

## Authority and scope

- This repository is an independent, from-scratch project. Do not clone, fork, import, copy or adapt Steam Library Matrix code or assets as a foundation.
- Current stage: focused SC-5-06/07 reader closure after accepted11ffd3b/CI47697307434. Preserve1,253 prior identities plus83 new cases (1,336 each Python3.12/3.13/3.14), migrationsv1–v21, dependencies/contracts/history and permanently spent ledgers. Actual owner-approved LOCAL AUTHORED-only readonly/offline namespace rehearsal passed success/injected-stop/cancellation with source identities/modes/hashes preserved and complete teardown; no actual G1 access/view/approval. Canonical G1 digest transcription reconciled by explicit owner correction, selection=false unchanged. The ONE corrected NC-1 attempt stopped at original_stage_shape because the owner lacked the original root audit locator; no new stage/config/validation/reload or retry. Preserve prior audits/masks; separately reviewed readonly locator verification/prefill and fresh attempt authority are required. First-start bridge-source AND gateway-destination INPUT rules, exact enablement/rollback and independent backup/key recovery remain proposals; no Tower access. Compose installation-only two findings/xattr boundary/December12,2026 00:00 Eastern expiry and earlier invalidations remain, no operational acceptance. Resulting app image needs independent exact-image applicability review, no prior waiver transfer. Publish one consolidated checkpoint with normal hosted CI then STOP independent review. No actual G1/provider/archive request/activation, credentials/personal access, host retry/config publication/unmask/start/network/group/firewall/sysctl/deployment, correspondence, final PR/merge/release. PRICE-01/full production/security/v1 HOLD; E-3/E-6/E-4 accepted limits remain; N-1 deferred.
- Maintain the same local project folder throughout all development phases. Use focused branches in this checkout; do not relocate the project or create separate development worktrees unless the maintainer changes this rule.
- Read README.md and docs/V1-ACCEPTANCE-SPEC.md, docs/REQUIREMENTS.md, docs/ARCHITECTURE.md, docs/ROADMAP.md and docs/DECISIONS.md before making changes. The accepted v1 specification governs release scope, acceptance and phase gates. The accepted security specification remains normative. Distinguish approved requirements from proposals. Record material decisions; do not silently expand scope.
- Map each authorized work package to acceptance IDs; report measured evidence, failures, skipped tests and unresolved provider gates. Do not treat conditional integrations as delivered without qualification or explicit release exceptions.
- Work on focused branches and use reviewable pull requests after the initial planning baseline. Never rewrite shared history or merge without authorization. Report actual changes, test results, known gaps and next steps; never claim unexecuted tests passed.

## Technical principles (approved stack and operating defaults)

- Use modular Python, FastAPI, Jinja2/HTMX, SQLite, TOML and Docker Compose. Preserve the polished dark-mode gaming UI requirement. Avoid mandatory AI, paid APIs, subscriptions, extra databases and microservices.
- Design multi-profile support from inception; separate Steam profile identity from application authentication and enforce profile access server-side. Use profile-scoped personal records and shared game metadata.
- Support Steam and authorized Steam-key retailers, configurable unattended synchronization, in-app notifications and optional ntfy. Design for general public use, not a particular private network.
- Separate provider fetches, persistence, domain logic, UI and scheduled work. Identify Steam games by AppID; keep user-specific records separate from shared metadata.
- Treat missing, stale, private, failed and empty responses distinctly. Preserve last-known-good data; never delete ownership based on an ambiguous or failed fetch.
- Use bounded timeouts, throttling, retries with jitter, idempotent updates, single-flight scheduling, transactional migrations and consistent backups. Avoid notification duplication across restarts.
- Show source, freshness and uncertainty. Do not equate ProtonDB rating with hardware benchmarks or Steam Deck verification. Do not infer completion solely from playtime.
- Verify provider terms, access methods and redistribution rights before implementing integrations; document provenance and fallback behavior.

## Security and public-repository rules

- Follow approved security specification docs/SECURITY-PRIVACY.md and acceptance gates. Consult docs/PROVIDER-TECHNICAL-VALIDATION.md for provider contracts, evidence levels, and unresolved enablement gates. Do not implement the deprecated Steam appreviews endpoint. Do not expose a LAN service before security acceptance and explicit deployment authorization.

- No real credentials, Steam IDs, private library exports, personal configuration, internal addresses, production logs or live databases in commits, tests, artifacts or public issues. Use synthetic fixtures and redacted evidence.
- Read-only Steam access; no automated purchasing, account modification or collection of Steam passwords/session cookies. Do not bypass provider access controls.
- Bind locally by default; LAN access must be explicitly configured with appropriate authentication and transport protection. Use least privilege, non-root containers, narrow mounts and redacted logging.
- CI must use standard GitHub-hosted runners, not personal self-hosted runners. Minimize workflow permissions, pin third-party actions to reviewed immutable SHAs when introduced, and never expose secrets to untrusted PRs.
- Use deterministic mocked provider tests by default; live integration tests must be separately authorized and opt-in. Test failures, malformed responses, retries, concurrent sync, migrations, backups, and restoration as applicable.
- No automatic dependency or production deployment changes without review. Maintain reproducible dependency locks and document installation and rollback.
