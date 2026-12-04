# UI design brief

Current scope: the maintainer accepts actual November technical and bounded Linux desktop/streaming-host qualitative COMP-01/03 qualification. Final Phase4 engineering verification and PR are authorized; see [final scope and traceability](PHASE-4-FINAL.md). The November acquisition budget is permanently spent. No additional provider request, credentials/personal access, correspondence/delivery, ordinary real-cache activation, deployment, merge or Phase5. All outstanding v1 and conditional/security/licensing/production gates remain; no release exception or production readiness is implied.

## Approved direction

A polished, modern, dark-mode gaming dashboard that feels like a purpose-built gaming product rather than a generic administration interface. The maintainer explicitly approved the overall visual direction and authenticated working demo at checkpoint a06fdd6, then authorized Phase 2A.3. Later feature screens remain outside this shell scope.

## Brand emblem

![SteamCompass compass emblem](assets/steamcompass.svg)

The maintainer selected the original navy compass design with a blue and silver northeast-pointing needle. The canonical vector asset is [steamcompass.svg](assets/steamcompass.svg). Preserve its proportions, transparent outer background and colors; reuse it for the README and future application branding. Small-size favicon and application icon treatments may be derived from this asset after visual testing. It contains no Valve logos or external artwork.

| Brand color | Hex |
|---|---|
| Compass face | `#162332` |
| Rim | `#54778e` |
| Dial markings | `#8ba5b9` |
| Cardinal marks | `#d3e0e8` |
| Blue needle | `#5db4e3` |
| Silver-blue needle | `#7690a3` |

Tagline: **Know what you own. Know what runs. Know what to play.**

## Proposed visual system

Deep navy/charcoal surfaces, restrained blue accent, clear typography and generous artwork. Use original SteamCompass branding; avoid implying Valve affiliation. Use consistent labeled compatibility and deal indicators, with accessible contrast, keyboard navigation, visible focus, scalable text and reduced-motion support. Never convey state by color alone. Avoid decorative clutter and unnecessary animation.

## Proposed navigation and screens

| Screen | Primary purpose |
|---|---|
| Overview | Actionable recommendations, library and backlog summary, wishlist highlights; unobtrusive sync freshness. |
| Library | Cover grid and sortable compact table; quick search, combinable filters, saved searches and game detail. |
| Game detail | Artwork, reviews, playtime, compatibility evidence, achievement progress, completion estimates, personal notes, links to Steam. |
| Discover | Device and session-aware game picker with explainable recommendations. |
| Backlog | Personal statuses, goals or queues, filters, statistics and exclusions. |
| Wishlist | Current/historical prices, target price, retailer/edition/activation distinctions, price history where available and alert status. |
| Alerts | Alert history and preferences; deduplicated meaningful events. |
| Settings / health | Profiles, provider configuration, manual refresh, last success, stale and unavailable data, diagnostics. Keep administrative detail off the primary dashboard. |

Use a collapsible sidebar on desktop and compact navigation on small screens. Device context should distinguish Linux desktop, Steam Deck and streamed play; switching context should not change remote source facts.

## Proposed interaction acceptance

- Desktop and handheld/mobile layouts remain usable without horizontal overflow in primary views; wide tables can scroll within their container.
- Search and filters combine predictably, with clear reset and empty states. Grid and compact table offer equivalent core information.
- All game and provider data states distinguish unknown, stale, unavailable and valid empty results.
- Art loading errors use local placeholders. No unlicensed assets or personal data in public screenshots or test fixtures.
- Price and compatibility detail identify evidence, freshness and uncertainty; personal notes remain distinct from external observations.
- Prioritize fast perceived response, pagination or progressive loading for large libraries, and accessible interactions.
- Test responsive widths (including 1280x800 handheld landscape and narrow phone widths), keyboard interaction and representative loading/error states with synthetic data.

Validate the visual concept with the maintainer before extensive UI implementation. The approved Python/FastAPI/Jinja2/HTMX stack is compatible with a polished design; choose detailed frontend tooling within that architecture. Include a profile selector and clear active-profile context; never treat UI profile selection as authorization.

## Phase 2A limited working review

The [intermediate visual sample](visual-review/REVIEW.md) uses the approved emblem and palette, local original geometric artwork and synthetic records. Actual browser screenshots cover desktop 1440×900, handheld landscape 1280×800 and mobile 390×844 plus login/setup/error states. This is proposed design awaiting explicit maintainer approval, not final dashboard acceptance or authorization for extensive frontend work.


## Approved Phase 2A.3 refinements

Normal-instance Overview reuses the approved emblem, palette, typography, artwork placeholders and responsive navigation. Reduce vertical spacing modestly; secondary record/health text is 12px at handheld landscape rather than 9–10px. Preserve straightforward Library Overview, Profiles & consent, Settings / health and Account labels with compass branding. Backlog and Alerts remain explicitly forthcoming navigation spans. Mobile's short navigation strip is sticky; account/settings menu remains keyboard accessible. Collapsed desktop links retain explicit accessible names.

[Final actual browser evidence](phase-2a-evidence/REVIEW.md) covers both normal and isolated-demo instances, three required resolutions and authentication/error states. No physical Steam Deck OLED was available for direct comfort testing; the 1280×800 actual-render checks and larger metadata text support review but do not claim hardware qualification or complete WCAG certification.

## Phase 2B Library extension

Preserve the accepted emblem, dark palette, typography, sidebar/mobile navigation, local geometric artwork and CSP. Library is functional; Discover/Wishlist/Backlog/Alerts remain unavailable future labels. Authenticated grid/table share the same bounded query and detail route. GET forms use same-origin HTMX with ordinary GET fallback; visible filters, reset, matching count, deterministic sort, page controls and encoded validated back context. Compact table scrolls within its container on small displays; page itself must not overflow. Local thumbnails/secondary labels remain readable at emulated handheld dimensions; no physical OLED/device verification is claimed.

Unknown is distinct from no/zero; aggregate review thresholds are local filter rules, not provider rating labels. Detail shows independent activity counters, field provenance/date/age/conflicts, separate Valve/Linux/community evidence, achievement availability and CSRF-protected notes. Local report policy and counts remain explicit, never an official tier, benchmark or success probability. Missing/failed providers have source links and honest unavailable states; no deceptive refresh button. Reduced motion, labels, keyboard focus and contrast are checked in actual Chromium for normal and isolated-demo instances at 1440×900, 1280×800 and 390×844. See phase-2b-evidence.


## Compatibility context refinement

See [normalization checkpoint](PHASE-2B-NORMALIZATION.md) and [licensed-cache contracts/method](PROTONDB-LICENSED-CACHE.md). Personal migrations v1–v6 are unchanged. Shared strict typed streaming validation and context-only questionnaire field evidence are implemented; ordinary real-cache reads and provider transports stay closed. All screenshots/tests use authored synthetic data. Preserve final Phase2B HOLD and require separate schema/outcome/license/activation review.

## Phase 3 partial UI checkpoint

Wishlist and Alerts are real protected destinations using actual authorized local records. Authored disposable demo prices/targets/unknown/voucher/stale observations and alert history extend the approved emblem/palette/local geometric art. Details preserve original safe offer links and distinguish broad provider lows from strict qualifying evidence; discrete chart marks do not interpolate unknown gaps. Administrator credential status returns no values; actual entry remains closed. [Partial normal/demo Chromium evidence](phase-3-evidence/browser-checkpoint.json) covers three sizes; full Phase3 forms/status/accessibility/performance acceptance is still in progress. No physical OLED or formal certification claimed.

Phase3 post-qualification adds protected notification staging/status and aggregate delivery diagnostics, per-requester/per-profile pricing job progress, and independent broad historical-source refresh status. Broad provider lows, retailer scope and explicit no-offer gaps remain nonqualifying; no implied continuous curve or strict low alert. Synthetic .example destination input clears on success; stored hostname/topic/address/token/digest are not reflected. Normal entry remains closed. Expanded Chromium normal/demo verification covers preview/commit imports, rule enable/disable with retained revisions, individual read/unread, credential lifecycle and protected invented destination staging at1440×900,1280×800 and390×844. Current evidence is separate from earlier frozen screenshots.

SC-3-01 final presentation labels chart points as retained installation observations applicable to this profile's active intervals. Profile recorded combined/direct-Steam lows, known tracking boundary/migration boundary and independent rule baselines are explicit; paused/pre-start observations are excluded from profile history. Starting paused creates no fabricated interval. Resumed alert evaluation needs a current-interval observation. Shared retrieval dates, refresh attempts/counts and other profile identity/activity are not shown in price history; private progress links to the authorized Settings view. Broad provider lows may predate tracking and remain nonqualifying. Final browser evidence has a separate directory and includes focused history screenshots plus new-overlapping-profile checks; earlier measured artifacts remain unchanged.

## Phase4 personal workflows

Backlog, Discover and Devices are protected destinations in the existing sidebar/mobile navigation. Backlog uses explicit application denominators and confirmed-game counts; no inferred completion percentage. Discover shows device/execution context, useful session length, confirmed mode constraints, advanced backlog/tag/genre/controller/completion/uncertainty controls, whole-population counts, deterministic reasons/components and uniform random selection. Game detail separates general notes, private backlog/estimates and device experience from provider facts. Device settings allow optional unknown hardware and explicit unresolved streaming hosts. Overview links to the local backlog and picker; no invented live recommendation area.

Existing emblem/palette/system typography/local geometric artwork/CSP remain. Ordinary forms/navigation work without JavaScript under the narrow same-origin navigation proof in D-030. Authored normal/demo Chromium checks cover1440×900,1280×800,390×844, no-candidate/unknown/profile/device/status/note/search/random states, keyboard/focus/reduced motion/overflow. Current evidence is retained separately in `phase-4-evidence`; prior screenshots/ledgers remain unchanged. Physical handheld, other engines and formal accessibility certification remain unverified.
