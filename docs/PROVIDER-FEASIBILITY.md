# Provider feasibility plan

Status: open. Initial documentation research is recorded in [Provider feasibility and selection report](PROVIDER-ASSESSMENT.md) (2026-11-29); maintainer review and validation gates remain pending. This is a research and validation plan, not evidence of successful integration or approval of any provider. No live account probes or credentials are authorized by this document.

Phase 0A public technical research is recorded in [Provider Technical Validation and Integration Contracts](PROVIDER-TECHNICAL-VALIDATION.md). Remaining public checks were blocked by research tooling; authenticated Phase 0B and final acceptance are still pending separate authorization.

## Pricing provider disposition

ITAD is the selected initial candidate under [D-010](DECISIONS.md). Proceed with design for small-scale personal self-hosted use; written clarification is not a prerequisite to planning. Before live use or distributing an enabled integration, verify applicable terms, registration requirements and permitted use; resolve material ambiguity as needed. Reassess if adoption, publicity, usage or policies change. No provider permission is inferred from this decision. CheapShark is deferred unless needed.

## Candidate sources and fallback

| Capability | Candidate | Questions and fallback |
|---|---|---|
| Inventory / playtime | Official Steam Web API | Key eligibility, profile visibility, per-profile limits, empty/error semantics; investigate authorized manual import if inaccessible. |
| Achievements | Steam Web API | Game/profile availability, privacy, rate limits; display unavailable when unsupported. |
| Artwork / store metadata / multiplayer | Steam store and CDN | Supported access, rights to display/cache, categories and locale; placeholders and unknown fields. |
| Reviews | Steam review data | Supported access, aggregate counts and freshness; unavailable state. |
| Deck compatibility | Steam compatibility data | Permitted endpoint and stability, status mapping; unknown rather than inference. |
| ProtonDB / hardware observations | Community data or permitted exports | Terms, license, attribution, update cadence and report-level hardware coverage; link out or show unknown if access is not viable. |
| Wishlist | Steam wishlist data | Documented vs undocumented access, privacy, pagination, completeness; manual wishlist fallback. |
| Current and historic prices | Steam plus selected IsThereAnyDeal; CheapShark deferred | Public distribution permission, free tier, retailer authorization, Steam activation, edition/region/currency mapping, historical scope; local observations or disable unsupported comparisons. |
| Completion estimates | Permitted third-party data | License, lawful access, stable identifiers and matching confidence; manual estimates or unknown. |
| Notifications | Local in-app center; optional ntfy | Self-hosting and hosted-service terms, authentication and privacy; in-app delivery independent of ntfy. |

## Evaluation record required per provider

Record dated primary documentation and terms links; access method; credentials and privacy; quotas and costs; data rights, attribution, caching and redistribution; supported fields; expected failure modes; identifiers and coverage; sample validation method; fallback; recommendation (adopt, conditional, defer or reject). Distinguish documented support, observed behavior and unverified assumptions. Do not bypass access restrictions or use production account data in public evidence.

## Gate

First perform documentation-only research. If empirical checks remain necessary, obtain separate authorization and use minimal permitted requests with synthetic or consenting test data; keep sensitive evidence private. Do not begin implementation until the maintainer reviews the feasibility findings, outstanding risks and detailed requirements and explicitly authorizes Phase 1. Unsupported features remain visible in the roadmap rather than being silently removed.
