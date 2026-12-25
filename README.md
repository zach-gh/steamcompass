<p align="center">

  <img src="docs/assets/steamcompass.svg" alt="SteamCompass compass emblem" width="128" height="128">
</p>

<h1 align="center">SteamCompass</h1>

<p align="center"><strong>Know what you own. Know what runs. Know what to play.</strong></p>

SteamCompass is a planned self-hosted gaming library intelligence dashboard for Steam, focused on Linux and Steam Deck compatibility, backlog management, personalized game recommendations and a personal wishlist.

## Project status

[Native single-owner beta](docs/phase-5-beta/native.md) · Offline qualification build. Direct HTTPS on loopback, a separately supervised worker and encrypted backup recovery are available for synthetic rehearsal. Owner installation, boot recovery and independent backup retrieval remain unverified. The Steam transport stays closed.

[Persistent private beta](docs/phase-5-beta/persistent.md) · The operator verified S-2 across a worker restart. All four requests were used. Ordinary Steam access remains closed pending separate qualification and authorization.

[Practical v1.0 integration status](docs/phase-5-integration/README.md) · Offline features frozen at `322034f`. Steam sync, aggregate reviews, community evidence and non-pricing notifications remain required. Manual wishlist entries and notes remain. Price tracking and deal alerts have been removed from the roadmap. [Accepted allocation](docs/V1-ACCEPTANCE-SPEC.md#current-release-allocation). Live activation, deployment and release remain on hold.

### Earlier checkpoints

Latest evidence (December8,2026 Eastern): [NE-1A INCOMPLETE findings and NE-1B preparation](docs/PHASE-5-NE1-RESULTS.md). One bounded read-only inspection completed with retained caps/races and three inspector defects; no repeat was performed. Exact VM-only fixture/controller/network artifacts remain closed and unapproved. [Official remediation recommendation](docs/PHASE-5-NE1-ADVISORY-RECOMMENDATION.md) grants no waiver/deadline. First-start stays NO-GO; no VM, runtime, probe or host configuration operation is authorized.

Current controller review: accepted4bc7850 is preparation only. Strict status parsing and independent guardian/lease/start serialization are implemented with closed host entrypoints and nonroot scratch-process evidence. [Bounded next-evidence plan](docs/PHASE-5-FIRST-START-NEXT-EVIDENCE.md) is proposed, unexecuted. Source inspection corrects the earlier assumption: stock Engine startup invokes `runc features`; vulnerable-function/live reachability remains distinct. No operational waiver or active advisory deadline exists. First-start stays NO-GO; no privileged inspection/rehearsal, runtime, network or firewall operation is authorized.

Current direction (December 10, 2026 Eastern). [Mojito delivery checkpoint](docs/PHASE-5-MOJITO-CHECKPOINT.md) prioritizes a provider-disabled LAN milestone and keeps the finite private ITAD pricing check separately gated. Awcachy connected-preview work is paused. Mojito first-start, deployment and public v1.0 remain held.

Current review package (December 9, 2026 Eastern). The [five scoped IPv4 reads](docs/PHASE-5-HTTPS-IPV4-SCOPED-REVIEW.md) close the recorded decoding gap. The [original preparation report](docs/PHASE-5-HTTPS-PREPARATION-RESULTS.md) retains its INCOMPLETE receipt. Acquisition, installation and connected launch remain HOLD.

Latest review package (December 9, 2026 Eastern): [targeted HTTPS ingress/package decision](docs/PHASE-5-HTTPS-TARGETED-DECISION.md). Bounded privileged capture remains INCOMPLETE after declared caps; cached explicit package plan is not verified payload/hook acceptance. Standard platform pipe-lease/unit lifetime is proposed only. Connected-preview launch remains HOLD; no further inspection/mutation/execution authority.

Latest planning evidence (December 9, 2026 Eastern): [native HTTPS feasibility](docs/PHASE-5-NATIVE-HTTPS-FEASIBILITY.md) found no installed native proxy, available selected ports and unresolved privileged ingress/client/trust evidence. The laptop/phone preview remains unlaunched; scope-specific synthetic acceptance is separate from daily use and production.

Latest accepted usable milestone (December 9, 2026 Eastern): [completed synthetic desktop-loopback preview](docs/PHASE-5-DESKTOP-PREVIEW.md), with owner-observed UI results separated from automated state/shutdown evidence. [Laptop/phone HTTPS next-milestone proposal](docs/PHASE-5-SYNTHETIC-HTTPS-NEXT.md) is planning only. No new preview, runtime replacement or LAN exposure is authorized; Mojito first-start remains NO-GO and all HOLDs remain.

Current preparation: [NONPERSISTENT Engine-only first-start draft](docs/PHASE-5-NONPERSISTENT-FIRST-START.md) and [operational advisory refresh](docs/PHASE-5-FIRST-START-OPERATIONAL-ADVISORIES.md). Accepted bounded read-only facts remain separate from startup acceptance. The focused review includes a proposed pre-exposure IPv6-disabled owned bridge, two-table guard, finite controller and seven probe cells, with authored/static evidence and precise missing kernel/bypass/bootstrap/peer/advisory decisions. First-start remains NO-GO; publication authorizes no execution.

Current no-start configuration checkpoint: ONE fresh corrected NC-1 passed exact installed dockerd validation, saved all three snapshots and required zero-difference comparisons, then created only the approved daemon JSON/root-only socket drop-in and one required parent directory plus daemon-reload. All three masks remain, units inactive and runtime socket/process/bridge absent. Earlier stopped attempts and their temporally separate readonly readback remain preserved. See [actual NC-1 result, exact host changes and limitations](docs/PHASE-5-NC1-CONFIRMED.md). All1,336 test identities, implementation, migrations, dependencies and historical evidence remain unchanged. G1's accepted finite authority remains permanently spent/unselected; ordinary/public licensing, mandatory pricing, first startup, deployment and full production/security/public v1 remain HOLD. Stop for independent review.

## Phase 5 engineering checkpoint

[Implementation and measured evidence](docs/PHASE-5-IMPLEMENTATION.md) · [Release-readiness register](docs/PHASE-5-RELEASE-READINESS.md) · [Operator guide](docs/PHASE-5-OPERATIONS.md) · [Provider qualification proposals](docs/PHASE-5-PROVIDER-QUALIFICATION.md) · [Mojito prerequisite findings and plan](docs/PHASE-5-MOJITO-DEPLOYMENT.md). Actual provider activation, deployment and full v1 release remain gated.

## Development

See [developer workflow](docs/DEVELOPMENT.md) and the [Phase 1C implementation record](docs/PHASE-1C-IMPLEMENTATION.md) for installation, checks, evidence and limitations. Keep the same local project folder across phases.

## Planned capabilities

- Search and filter owned games, playtime, genres, multiplayer features and compatibility.
- Compare Linux desktop, Steam Deck and streaming suitability; retain personal compatibility notes.
- Manage a backlog and discover suitable games using explainable recommendations.
- Save games to your wishlist, import a local list and annotate each game.
- Run unattended on a home server with a responsive browser dashboard and local data storage.

## Design direction

Independent, Linux-first, open source, self-hosted and read-only with respect to Steam accounts. The approved stack is Python, FastAPI, Jinja2/HTMX, SQLite, TOML and Docker Compose. The design supports multiple Steam profiles, unattended refresh, authorized Steam-key retailer pricing, in-app notifications and optional ntfy. Secure LAN operation is intended, without public exposure by default. No mandatory paid API, subscription or AI service is permitted for the core product. Provider feasibility and detailed design remain under review.

## Planning documents

- [v1.0 requirements and implementation acceptance specification](docs/V1-ACCEPTANCE-SPEC.md) — accepted release baseline
- [Requirements](docs/REQUIREMENTS.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Roadmap](docs/ROADMAP.md)
- [Decision log](docs/DECISIONS.md)
- [UI design brief](docs/UI-DESIGN.md)
- [Provider feasibility plan](docs/PROVIDER-FEASIBILITY.md)
- [Provider technical validation and integration contracts](docs/PROVIDER-TECHNICAL-VALIDATION.md)
- [Development instructions](AGENTS.md)
- [Contributing](CONTRIBUTING.md)
- [Security policy](SECURITY.md)
- [Security, authentication and privacy specification](docs/SECURITY-PRIVACY.md)

## License and affiliation

MIT licensed. SteamCompass is an independent project, not affiliated with or endorsed by Valve. Steam and Steam Deck are trademarks of Valve Corporation. Third-party data and services retain their own terms and licenses.
