# Roadmap

Current authorization: Phase 2B bounded engineering accepted and PR #16 merged at `907e2a5b5320c62af59854f33ac6d91809655fe3`. Phase 3 synthetic implementation, verification and public documentation/source/terms research are explicitly authorized. See [Phase 3 implementation](PHASE-3-IMPLEMENTATION.md). Actual provider operations, real credentials/personal access, external notification delivery, operational activation, deployment and Phase 4 remain separately gated.

The architecture, security and operating defaults are approved. See the [v1.0 acceptance specification](V1-ACCEPTANCE-SPEC.md) for accepted detailed phase subdivisions, acceptance IDs and release gates. Phase execution requires explicit authorization; specification approval alone does not start Phase 1. No dates or implementation claims are implied.

| Phase | Deliverable | Exit criteria |
|---|---|---|
| 0 — planning | Requirements, provider feasibility, architecture and security decisions | Maintainer approves v1 acceptance specification; limited live evidence and remaining provider-specific gates documented; authentication and data isolation designed; no credentials in repository; explicit Phase 1 authorization. |
| 1 — core | Python package, config, multi-profile database, Steam import, provider interfaces, CLI | Synthetic 5k/10k fixtures; scope boundaries; repeatable import; correct failure handling; local performance evidence; hosted CI green. |
| 2 — dashboard | Protected setup/auth, library browser, search/filter, reviews, compatibility, metadata, achievements and sync health | Responsive UI; accessible states; deterministic tests; missing/stale data shown. |
| 3 — deals | Wishlist, current/historical pricing, target rules, scheduling and alerts | Terms approved; deduplication and restart recovery; no misleading price comparisons. |
| 4 — recommendations | Backlog, device profiles, saved searches, game picker, conditional estimates and compatibility alerts | Transparent ranking; personal overrides; no unsupported hardware claims. |
| 5 — release | Secure container, install/upgrade/backup/restore docs, versioned release | All mandatory acceptance criteria and security gates; explicitly approved conditional release exceptions; clean deployment and rollback test; end-to-end acceptance; separate release and production authorization. |
| 6 — optional | Additional stores, Steam Families, AI/MCP, client integration | Separate scope and privacy review. |

For each authorized phase use focused branches, documented acceptance criteria, automated tests and reviewable PRs. Do not deploy automatically. Keep scope manageable; avoid recreating unrelated gaming services.

## Authorized phase status, 2026-11-30

Phase 2A accepted and PR #15 merged at bb995dc. Phase 2B synthetic Library/enrichment/compatibility work is authorized on codex/phase-2b-library-compatibility in the same checkout. The provider qualification checkpoint is HOLD for explicit separate permission; no final Phase 2B acceptance, premature final PR, Phase 3, actual provider activation or deployment. See PHASE-2B-IMPLEMENTATION.md for measured evidence and PHASE-2B-PROVIDER-QUALIFICATION.md for next decisions.

## Current Phase 3 review checkpoint, 2026-12-02

Phase2B was accepted/PR#16 merged; Phase3 synthetic implementation is authorized in the same checkout. Category A was separately approved at c1d1666, executed once and consumed with PASS_LIMITED_SHAPE. B/C are deferred, D closed. Current local engineering/browser/performance evidence and the [proposed acceptance scope](PHASE-3-ACCEPTANCE-CHECKPOINT.md) are being prepared for independent review. Mandatory actual offer/retailer/edition and strict historical comparability, provider rights/quota/retention, operational/security and production recovery gates are not waived. No premature final PR, merge, activation, deployment or Phase4.

## Final bounded Phase3 completion authorization

Maintainer accepted the checkpoint engineering scope subject to SC-3-01/02 and final checks, and explicitly authorized proceeding directly to the final Phase3 PR. Corrections, v16 scope/state contracts and [final disposition](PHASE-3-FINAL.md) preserve mandatory actual pricing/historical and all operational/provider/production gates. [Direct-Steam-first qualification plan](PRICING-QUALIFICATION-ACTIVATION-PLAN.md) retains authorized retailers as the next qualified extension; the provider inquiry is unsent. No intermediate permission round is required because B/C remain deferred. No merge, new actual provider request, personal access, external message, activation, deployment or Phase4.
