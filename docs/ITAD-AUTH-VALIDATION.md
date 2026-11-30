# Authenticated IsThereAnyDeal validation evidence

Run start: 2026-11-30T00:54:42.504731+00:00 (November 29 US Eastern). Evidence: maintainer-provided sanitized terminal output from authorized local read-only validation harness. Maintainer answered yes to reviewing current terms, confirming permitted use, and authorizing the requests. This records the maintainer's attestation, not an independent provider approval or legal determination. No credentials, UUIDs, offer URLs, monetary values, raw responses, account data or network details included. Public example games only. No retries, purchases, account changes or persisted credentials reported.

## Results

Seven requests, all HTTP 200 and PASS_SHAPE. No authenticated request failed in this run.

| Method | Scope | Result |
|---|---|---|
| GET /service/shops/v1 | US | Steam uniquely identified as shop ID 61 |
| GET /games/lookup/v1 | AppID 220 | Mapping shape passed |
| GET /games/lookup/v1 | AppID 620 | Mapping shape passed |
| GET /games/lookup/v1 | AppID 413150 | Mapping shape passed |
| POST /games/prices/v3 | Three mapped IDs, US | 3 returned records, 0 missing IDs; 5 offers; USD only |
| POST /games/historylow/v1 | Three mapped IDs, US | 3 returned records, 0 missing IDs; 3 low records, all attributed to Steam; USD only |
| POST /games/storelow/v2 | Three mapped IDs, US, Steam shop | 3 returned records, 0 missing IDs; 3 low records, all attributed to Steam; USD only |

Current-price response: 5 offers, 3 Steam offers, 2 offers with DRM entries, 3 offers without DRM entries. The sanitized evidence does not establish the intersection between storefront and DRM groups, actual DRM names, edition comparability, retailer authorization or offer price accuracy.

END result RUN_COMPLETE. Scope no app changes or persisted credentials.

## Design implications

- ITAD D-010 selected integration now has limited empirical evidence for key-authenticated game mapping, batched current-price and both historical-low endpoints. Retain per-installation terms/registration/permission gates and dynamic shop discovery.
- Use provider-preserved price, currency, shop, timestamp, activation and offer URL values. Do not alter affiliate links. No cross-currency or cross-edition assumptions.
- Direct Steam storefront offers may be classified as such from verified shop identity. Third-party offers require affirmative evidence of Steam activation, retailer eligibility and edition comparability before inclusion in strict Steam-key alerts; missing DRM is unknown, not DRM-free or Steam-compatible.
- Historical-low scope must be explicit; general history may include other shops or activation types. In this small run all general lows happened to be attributed to Steam, which does not establish a universal rule or equality of monetary values.
- Batch up to 200 game UUIDs per documented price/history-low request; only a three-ID batch was actually tested. Bulk shop-ID mapping was not tested. Deduplicate IDs and separate region/retailer policies; budget mapping and retry traffic separately.
- Missing IDs, zero offers, invalid credentials, quota/429, mapping conflicts, stale offers, vouchers, currency precision, regional availability, non-Steam DRM and historical scope mismatch need synthetic contract tests. Do not claim live error-path validation or maximum batch qualification. Confirm actual quota at app setup and use conservative caching.
- No personal wishlist, collection or account OAuth access was needed. No purchases or account modifications.

## Gate disposition

Limited live ITAD shape qualification PASS. Core Steam ownership/recent activity and public reviews/shop discovery also have separate successful evidence reports. ProtonDB archive and prefix checks passed, not full characterization. Achievements were skipped, optional providers and unofficial Steam integrations remain gated. This evidence does not authorize application implementation, deployment, unlimited automated access or public distribution of an enabled provider. Final v1.0 requirements and explicit Phase 1 authorization remain necessary.
