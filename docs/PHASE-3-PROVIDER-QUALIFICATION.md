# Phase 3 consolidated provider qualification proposal

Status: **HOLD — proposed, no actual operation authorized or executed.** This is a qualification checkpoint, not final Phase 3 acceptance. The reviewed revision is the commit publishing this document and its two harnesses; use its full Git SHA in any protected permit. A changed or dirty checkout invalidates the permit. Do not reuse earlier-phase budgets.

The maintainer must choose each category independently. Approval of A does not approve B, C or D. No registration, browser/session discovery, personal import, purchase, infrastructure change, deployment, automatic scheduling or Phase 4 is included. All existing application live gates remain closed. Remaining synthetic work is tracked in [the implementation record](PHASE-3-IMPLEMENTATION.md).

## Current research and permission limits

Research on 2026-12-02 used public documentation and provider-owned source only. ITAD's retrieved OpenAPI remains version 2.11.0 at [the pinned contract and embedded terms](https://github.com/IsThereAnyDeal/API/blob/7be4a2c68faad323ba770bfd32e1d4dc4f9c7c3f/dist/openapi.json). The documentation host returned 403 through research tooling; the provider-owned source was accessible. Source review established that shop-map is an array of id/title objects. An earlier synthetic dictionary fixture was corrected before any actual request.

D-010 remains conditional: individually authorized installation credentials, small-scale noncommercial self-hosted personal use, selected games only, no centralized service/global polling, attribution and original affiliate links preserved. The previous maintainer terms attestation and seven historical requests are not independent provider permission, current quota verification or renewed authorization. Before A, the maintainer must confirm current applicable registration/terms permit this exact test and existing key use. Material competition, redistribution, caching or retention ambiguity must be resolved with the provider before activation or enabled distribution. If this bounded test itself is not permitted, defer A; a local permit cannot grant provider rights. No registration or account acquisition is proposed here.

Valve's [Web API overview](https://partner.steamgames.com/doc/webapi_overview) and [terms](https://steamcommunity.com/dev/apiterms) did not establish a permitted, complete personal wishlist contract during this review. An inaccessible candidate documentation page is not proof no interface exists. For ntfy, the [publishing](https://docs.ntfy.sh/publish/) and [server access-control documentation](https://docs.ntfy.sh/config/#access-control) govern: requiring a token in our client does not establish that anonymous users cannot access the topic. Tokens inherit account permissions, so use a dedicated restricted account/token with operator-confirmed ACLs. No server inspection is included.

## Category A — ITAD, maximum ten requests

Proposed authorization: acquire an **existing, individually authorized installation API key through hidden local input**, persist it only temporarily in the protected qualification directory, and execute one standalone fixed plan against `https://api.isthereanydeal.com`. Use public example AppIDs 220, 620 and 413150, US/USD only. No personal Wishlist, SteamID, profile identity, notes, targets, alert preferences or Steam credential leaves the machine.

| Order | Method and fixed endpoint | Scope |
|---|---|---|
|1|GET `/service/shops/v1`|`country=US`, discover current regional retailers|
|2|GET `/service/shops/map/v1`|Cross-check dynamically discovered unique Steam retailer identity|
|3–5|GET `/games/lookup/v1`|One explicit `appid` lookup for each public example, validate distinct UUIDs and supported type|
|6|POST `/games/prices/v3`|Three resolved UUIDs, `country=US`, `deals=false`, `vouchers=false`, `capacity=5`, all retailers|
|7|POST `/games/prices/v3`|Same batch and parameters, `shops` restricted to dynamically discovered Steam ID|
|8|POST `/games/historylow/v1`|Same three UUIDs, `country=US`; broad provider-reported scope|
|9|POST `/games/storelow/v2`|Same batch/country, dynamic Steam `shops` filter|
|10|GET `/games/history/v2`|AppID 620's resolved UUID, US and dynamic Steam shop; returned default time window only|

Maximum ten dispatch intents, including the two unauthenticated discovery requests. One request at a time, at least one second between requests, ten seconds per request, 150 seconds overall. Body limit 2 MiB, verified TLS, fixed origin, header `ITAD-API-Key` only on game methods, no proxy-environment inheritance, redirect, retry, fallback, retailer URL fetch, additional endpoint or maximum-capacity live batch. Synthetic tests cover 1/200/201 boundaries independently.

Stop at the first transport/deadline/HTTP/encoding/schema/identity/region/currency/retailer disagreement, authorization denial, 429 or 503. A partial or missing game response stops the plan; valid empty offers are recorded as empty. Failures never renew the budget. The exclusive fsynced ledger is created before dispatch; interruption or failure consumes the run. Do not delete it to retry. Extra requests need a new reviewed plan and explicit approval.

Safe evidence: request count and HTTP statuses, public example AppIDs, regional retailer count, mapping outcome, offer counts, valid-empty counts, presence counts for DRM/vouchers/expiry, null lows and history gaps. USD decimal/integer consistency is validated; other currencies reject. No raw body, key, authenticated URL, retailer offer URL or personal record is saved. Actual account quota is **not established** by these calls; there is no account/registration/quota probing or deliberate limit test. If quota is not documented to the operator, record it as unresolved rather than estimating it.

`PASS_LIMITED_SHAPE` only validates the returned sample contracts. The harness assigns no strict edition, third-party retailer eligibility or Steam activation qualification. Absent DRM remains unknown; no voucher/expiry sample means unobserved, not validated. Filtered current prices do not narrow the broad all-store low. Default history is not all-time completeness. Permission, retention, redistribution, quota and equivalent edition/activation scope remain explicit activation gates even after shape success.

## Category B — conditional Steam wishlist, zero requests proposed

**Defer pending a permitted official read-only contract.** Do not enter a real Steam key, SteamID, share token, account password or cookie. No website scraping, personal account access, pagination probe or speculative interface request. WISH-01 automatic source retrieval stays outstanding; manual Wishlist, versioned imports, normalized synthetic source contracts and official Steam links remain available. A later proposal needs exact interface/terms, owner consent, visibility and complete-response/pagination semantics, protected input, privacy and its own finite budget. This proposal cannot authorize B by implication.

## Category C — optional ntfy, exactly one generic POST

Proposed authorization: use one maintainer-approved HTTPS origin/topic and an existing dedicated restricted bearer token through hidden local input; persist that token only temporarily in a separate protected directory; send exactly one body:

`A new SteamCompass alert is available`

The operator must confirm the topic's authenticated read/write ACL and anonymous-deny policy using existing knowledge/configuration. This proposal does not authorize inspecting or changing a server, creating accounts/tokens/topics, subscribing, testing anonymous access, reading prior messages or probing a destination. Provide the exact host/topic and approved literal connect addresses **through protected local configuration, never a public issue/commit**. If these prerequisites are unavailable, defer C.

One DNS resolution for the approved host and one connection attempt are part of this authorized send. DNS must match the exact approved address set. Select one literal address; verify the actual peer before reading the token; use trusted-system verified TLS with the original hostname/SNI. No re-resolution between validation/connect, proxy, insecure TLS, redirect, retry, alternate address or health probe. Loopback/link-local/metadata/reserved addresses reject. An exact RFC1918 address requires its own explicit narrow private exception; arbitrary private destinations reject. The standalone encoder cannot open a fallback connection. Three-second socket deadlines and a 30-second total deadline apply.

The ledger records one intent before DNS. Successful evidence requires a bounded JSON message receipt matching the exact generic body/topic and a receipt ID; publish only aggregate status, not ID/topic/destination/token. HTTP acknowledgement does not prove device receipt or human reading. A timeout, malformed acknowledgement, crash or post-send error can mean acceptance: record HOLD/possible acceptance, never retry. Exactly-once external delivery is not claimed. This test does not enable application outbox delivery or change existing infrastructure.

## Category D — operational activation, zero requests

**Closed and excluded from this request.** Standalone A/C success does not authorize application credentials, personal data import, workers/schedules, provider activation, actual ProtonDB cache use, LAN/public exposure, HTTPS deployment or Phase 4. Activation needs independently resolved permission/retention/quota, qualified evidence scope, persisted consent/access checks, protected real-entry and recovery prerequisites and a separate explicit authorization. No deployment in Phase 3.

## Protected local procedure, only after explicit approval

The version-controlled harnesses are [ITAD](../tools/qualify_itad.py) and [ntfy](../tools/qualify_ntfy.py). Their synthetic tests never make real network requests. Do not run either `prepare` or `run` before the corresponding explicit approval. Do not send credentials to chat. A permit is an operator record of already granted authorization, not a substitute for it.

1. Freeze the approved clean checkout at the published checkpoint's full SHA. Use the locked project environment. Select a service-owned directory outside the checkout/database, with trusted ancestors, mode 0700 and no symlink traversal. Use a separate directory for each category. Every input/ledger is owned regular, single-link mode 0600. Do not put secret paths or values in TOML, shell arguments, environment, logs or screenshots. Paths to protected directories are nonsecret operator inputs, but keep them out of public evidence if identifying.
2. After confirming the approval and provider-use prerequisites, the trusted operator writes `permit.json` locally with exactly `plan`, `reviewed_commit`, `terms_reviewed: true`, `use_permitted: true`, and `qualification_directory` (the exact absolute protected directory). Plan is `sc-phase3-itad-a-v1` for A or `sc-phase3-ntfy-c-v1` for C. Set reviewed_commit to the approved full SHA, never a branch name. All fields except the directory are nonsecret. False or missing prerequisites mean stop, not set true to bypass a gate.
3. For C only, write protected `destination.json` with exactly `url`, `addresses` (approved literal strings), `private_exception` (normally empty) and `restricted: true`. Add its SHA-256 as the permit's only extra field `destination_digest`. The approved destination details/digest stay local. Any destination change invalidates approval. No network discovery is performed while constructing this configuration.
4. In a private interactive terminal with shell tracing/terminal recording disabled, invoke the relevant module's `prepare --directory` operation. It prompts invisibly for the existing key/token, validates bounded printable ASCII input, and creates `credential.secret` atomically. No browser entry or echo, secret argv/environment/query parameter, account discovery or application credential persistence. This operation itself is separately restricted because it acquires/persists a real credential. Do not enter master keys or a Steam credential.
5. Invoke `run --directory` once in the same approved clean checkout. The exact commands are `python -m tools.qualify_itad run --directory PROTECTED_DIRECTORY` or `python -m tools.qualify_ntfy run --directory PROTECTED_DIRECTORY`, with the locked environment and checkout import path. The only command argument is a path. Each harness rechecks the permit/head and claims its exclusive category ledger before any actual request. Do not run both categories unless each was approved.
6. Normal completion/failure removes and fsyncs the temporary credential file. Keep the consumed protected ledger to prevent repetition; preserve sanitized aggregate evidence separately for review. After SIGKILL/power loss, inspect only the approved directory, remove any remaining `credential.secret` without displaying it, keep the ledger consumed, and reconcile possible external acceptance. No automatic recovery/retry. File removal is not guaranteed secure erasure, backup purge or Python memory zeroization. Do not back up temporary credential input; revoke/rotate a token separately if exposure is suspected.
7. Publish only manually reviewed aggregate result/stop classification with exact reviewed SHA and scope. Do not publish permits, destination files, raw bodies, receipt IDs or private paths. Preserve earlier ledgers unchanged. Keep both application transports disabled, irrespective of result.

## Checkpoint evidence and acceptance traceability

The earlier synthetic foundation checkpoint passed 707 tests on each locked noneditable Python 3.12/3.13/3.14 install, retained all 566 prior regressions and immutable v1–v6, and passed measured browser/resource checks; see [measured evidence](phase-3-evidence/README.md). That evidence is dated to its own checkpoint, not future changes. The current harness test results and full-suite checks are recorded in [the implementation record](PHASE-3-IMPLEMENTATION.md).

A supports PRICE-01 / D-010 contract qualification and SEC-05/06/08 preflight only. B preserves conditional WISH-01 as outstanding. C supports optional ALERT-01 delivery qualification and SEC-05/06 preflight only. D remains closed under OPS-01/02 and applicable SEC-01–09. No category independently passes full Phase 3, production security, backup/restore, qualitative compatibility or final v1 acceptance. A final Phase 3 PR/hosted final-head CI follows only after remaining implementation and applicable qualification or explicit deferral decisions.

Requested decisions at the published checkpoint: **approve or defer A; retain B's conditional deferral; approve or defer C with its protected destination prerequisites; keep D closed.** No actual request has been made to obtain this package's evidence.
