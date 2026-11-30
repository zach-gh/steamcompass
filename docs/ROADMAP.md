# Roadmap

Current authority: PR #13 merged; Phase 1B accepted and Phase 1C explicitly authorized for implementation/synthetic verification. See [implementation record](PHASE-1C-IMPLEMENTATION.md), [engine](STEAM-ENGINE.md) and [database](DATABASE.md). Phase 2A, real credentials/accounts/provider requests and deployment remain separately gated.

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
