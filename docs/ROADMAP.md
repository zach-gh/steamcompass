# Roadmap

Current scope: Phase 4 bounded engineering accepted and PR #18 merged at `9f3ec86a367e0d14f4cb00d73a04ad06ddfed402` (reviewed head `8cab98d5e278b255bd8b8f3480de7fdfc3f03179`). Phase 5 production engineering, synthetic verification, public documentation research and disposable local testing are authorized; see [Phase 5 implementation](PHASE-5-IMPLEMENTATION.md). Initial checkpoint excludes actual provider/archive access, real credential entry, personal access, correspondence, external delivery, real-cache activation, host changes, deployment, final PR, merge and release. Prior qualification budgets remain permanently spent. Every mandatory v1 requirement and conditional/provider/security/licensing gate remains in force; full v1 release is HOLD.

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

## Phase4 current checkpoint — 2026-12-02

Bounded Phase3 accepted/PR#17 merged; Phase4 is explicitly authorized, superseding older current-stage prohibitions above. BACK-01/COMP-02 and synthetic REC-01/LIB-04/compatibility ALERT-01 foundations are implemented in the same checkout. Mandatory qualitative COMP-01/03 remains HOLD; context-only evidence cannot pass REC-01 or Phase4. [Consolidated provider checkpoint](PHASE-4-PROVIDER-QUALIFICATION.md) proposes semantic resolution first and conditional IGDB deferral review. All earlier actual pricing/provider/security/production gates remain; no merge, activation, deployment or Phase5.

## Final bounded Phase4 review

The maintainer accepts actual restricted November qualitative COMP-01/03 for Linux desktop/explicit Linux streaming-host scope; the earlier mandatory qualification HOLD is superseded within that scope. [Final record](PHASE-4-FINAL.md) covers BACK-01/COMP-02/REC-01/compatibility ALERT-01/manual LIB-04 and applicable UI/CLI/OPS/SEC/NFR, final PR/hosted checks and preserved outstanding gates. No automatic Phase5 or merge; one-shot acquisition budget permanently spent.


## Phase 5 initial checkpoint

Bounded Phase4 accepted/PR#18 merged; initial Phase5 production engineering and synthetic/local disposable verification is authorized. [Consolidated checkpoint](PHASE-5-IMPLEMENTATION.md) and [full readiness register](PHASE-5-RELEASE-READINESS.md) distinguish engineering, private installation and public v1. No actual access/deployment/final PR or release in Checkpoint1; independently approved finite qualification, private deployment and final engineering/release review are later checkpoints. Mandatory pricing and every remaining provider/security/license/production gate remain.
