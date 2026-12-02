# Roadmap

Current authorization: bounded Phase 2B engineering completion after reviewed `fe0cb49c521ab2ca3a55c08ccfdd479e6c6ad6f4`. Context-only publication, synthetic verification and one separately budgeted final November qualification are authorized; if all nondeferred gates pass, publish the final PR and inspect hosted CI. [Final scope/evidence](PHASE-2B-FINAL.md) and [outstanding v1 register](OUTSTANDING-REQUIREMENTS.md) govern disposition. No merge, operational real-data activation, personal access, deployment, release exception or Phase 3.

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
