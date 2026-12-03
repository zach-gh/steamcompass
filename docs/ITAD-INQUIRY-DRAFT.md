# Unsent draft inquiry to ITAD

**Draft for maintainer review only. Not sent.** No account, message, issue or contact operation is authorized by this document. Maintainer chooses the provider's published contact route if separately deciding to send it.

Subject: Clarification for a small personal self-hosted price and Wishlist tool

Hello ITAD team,

We are independently developing SteamCompass, an open-source self-hosted Steam library/Wishlist tool for small noncommercial personal installations. Each installation would use its own authorized key, request only explicitly tracked games, preserve attribution and original affiliate URLs, and avoid a centralized pricing service or catalog polling. The adapter remains disabled. A previously authorized ten-request public-example test established limited response shape only.

Could you clarify the following before any operational integration?

1. Would this use, and distribution of an optionally enabled adapter, be permitted under your competition and registration conditions? Is separate approval needed?
2. Does a Steam AppID lookup identify only the ITAD game, or does it also guarantee the exact edition/package of every direct Steam offer? Is there authoritative SKU/package evidence for excluding deluxe editions, DLC, upgrades and bundles?
3. What evidence should identify direct Steam offers and their Steam activation when DRM is empty? What policy establishes third-party authorized retailers and affirmative Steam activation/edition scope?
4. What do offer timestamps and expiry mean? Do unbounded-capacity, non-voucher prices for a specified shop population establish completeness or authoritative removal, and at what observation cutoff? Can a later retrieval contain older or cached observations?
5. Can any historical method guarantee the same edition/activation/product and retailer scope as qualified current offers, with documented gaps and completeness? We currently treat broad lows as nonqualifying context.
6. What caching/retention/aggregation/deletion and redistribution conditions apply? Our proposals include30-day detailed normalized observations,90-day local alert events and profile-local comparable-low summaries across active tracking periods. Would those be permitted while preserving original affiliate links and labelling our derived summaries separately?
7. How should an installation establish its actual quota and permitted background schedule? We would batch/deduplicate selected IDs and enforce a conservative shared budget rather than assume a published default applies.

We would appreciate documentation or written scope guarantees and any limitations. Until these questions are resolved, actual strict offers/alerts, historical-low qualification and operational activation will remain unavailable.

Thank you.
