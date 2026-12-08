# First-start INPUT, enablement and recovery decision — UNAPPROVED

> Historical proposal/status record. December 7 update: NC-1 is accepted PASS_NO_START_CONFIG at9761b96; G1 completed once and remains permanently spent/unselected. Earlier NC-1/G1 stage statements below are historical. Current [first-start preparation](PHASE-5-NONPERSISTENT-FIRST-START.md) remains NO-GO pending current facts, complete procedures and independent review. No proposal below grants execution authority.

OPS/SEC-01/07 proposal only. No rule was loaded or kernel validated, no daemon started, no network allocated, no Tower access attempted. Corrected NC-1 stopped before configuration publication; original root audit locator must first be resolved by a separately reviewed readonly prerequisite, verified and prefilled for the owner. A fresh corrected attempt requires new authority. Original stopped records and masks remain preserved.

## Exact proposed INPUT guard

[Create-only nftables draft](phase-5-reader-closure-nc1-results/first-start-input-guard.UNAPPROVED.nft) defines only table inet steamcompass_first_start_guard, owned_bridges/owned_v4 sets and input_guard at priority-310. It drops every family arriving on owned docker0 and IPv4 local INPUT addressed to any accepted owned prefix, including original conntrack destination before DNAT. The four ranges are the inactive owner-accepted plan only, never live allocation evidence. Prefix coverage protects arbitrary future gateway addresses, including arrivals through physical, VPN and other interfaces. No owned-traffic exception is proposed. The chain's accept policy for unrelated traffic continues existing filtering and does not grant an exception through another chain. Lower priorities execute first; drop is terminal, while accept can encounter later chains. [Primary nftables semantics](https://netfilter.org/projects/nftables/manpage.html).

Before approval, privately inventory current native/compatibility hook priorities, NAT/mark/flowtable paths, interfaces, forwarding, routes/rules, wildcard listeners and VPN behavior. Prove this guard executes before relevant acceptance and that earlier transformations cannot bypass both current/original destination checks; equal-priority ordering is not sufficient. Preserve restricted-runner isolation, existing forwarding values and unrelated NAT/marks/rules. Fresh owner confirmation must cover offline/unobserved range reservations. IPv6 remains disabled for Docker; unexpected owned bridge IPv6 beyond reviewed link-local behavior stops first-start. No wildcard br-* ownership assumption: any future bridge name must be expressly bound to the owned set before creation. First-start permits no API clients, workloads or network creation.

Future publication must use one atomic create-only transaction; any existing table/set/chain collision stops. Bind rule comments, handles, set contents, owner and exact private before/after snapshots. No flush, broad restore or unrelated edit. Any later exception needs its own exact source/interface/destination/protocol/port/identity and separate approval; the current list is empty.

## Proposed bounded proof and rollback

A separately approved test may create only exact task probe namespace/veth names sc-fs-probe/sc-fs-host/sc-fs-ns, attach to owned docker0 and use a freshly confirmed unused address from its accepted subnet. No image or application container. Establish route and listener preconditions and prove bridge-origin rejection by the exact guard counter. Physical and VPN peers require their own owner-approved routing and bounded TCP/UDP probes to new gateway destinations; cap inspected wildcard endpoints at128. A timeout alone cannot prove filtering: require the intended ingress/route and matching counter increases. Keep private addresses/listener inventory local. No peer routing change or broad scan is authorized here. Compare existing restricted-runner allow/deny functionality and network semantics before/after. Prove root:root0600 Unix socket with no unexpected ACL and no TCP Docker listener.

Failures stop the exact task units, restore administrator masks and retain audit; never flush unrelated rules or remove others' networks. Retain the default-deny guard while any owned bridge/gateway can still exist, including after Engine stop. Guard removal requires separately reviewed proof that owned exposure is gone and exact ownership-bound removal. Successful first-start also returns to stopped/masked state pending independent review. No persistent operational acceptance follows a bounded test.

## Enablement decision before unmasking

Proposed default is NONpersistent first-start. Inventory every inherited wants link for docker.service, docker.socket and containerd.service with exact target/owner/inode and package helper state; masked status alone does not prove disablement. Separately authorize removal only of verified task-owned enablement links before temporary unmasking, avoiding unintended crash/reboot startup. Candidate paths are not verified current facts. Bind the exact three task mask symlinks and targets before unlinking; recreated masks have new inodes, so do not claim original inode equality afterward. Start only explicitly reviewed units after corrected config/drop-in identities, operational package advisory review, INPUT proof and recovery readiness pass. Persistent enablement, guard persistence and reboot testing need a later explicit decision.

## Independent backup and credential recovery

Tower is a candidate physically separate failure domain, subject to owner approval of storage, access, retention and security; no connection, share, credential or transfer was attempted. Proposed root /srv/steamcompass-recovery is illustrative and uncreated. Separate protected application data, configuration, credentials, backup and licensed-cache roles; directories0700/files0600, narrowly scoped operator access. Future appUID10001 is a deployment proposal, not permission to change current G1 owner or0600 files. Preserve source notices/method provenance and retention limits separately from personal DB/keys; never auto-reacquire, rebuild or reuse spent authority.

Use encrypted versioned backups with independently recoverable keys: keep a sealed offline owner recovery copy outside both primary host and Tower, with an independent owner login. Encryption whose only key is on the failed primary is insufficient. Proposed retention14 daily/8 weekly/6 monthly is subject to measured complete-set and staging capacity, not an invented size. An additional offline or immutable copy must survive shared administrative mistakes. No paid service is mandatory.

Before deployment, perform an independently approved isolated restore onto a replacement destination with external networking/providers/LAN exposure disabled. Verify key recovery, consistent SQLite/schema/integrity, config, ownership, authentication/session recovery and application backup/restore behavior. Credential rotation and real private backup transfer are separate authorized operations. A synthetic restore does not establish recovery of actual production keys or data.

## Prioritized release decisions

| Gate | Required next evidence | Status |
| --- | --- | --- |
| NC-1 | Verified original audit locator; separately authorized corrected no-start configuration | STOPPED; no retry |
| First-start / SEC-01/07 | Fresh host ordering/allocation/listener facts; owned bridge+destination guard; operational package decision; exact enablement rollback | HOLD; proposal only |
| Recovery / OPS | Independent owner-approved storage/key custody and isolated restore | HOLD; Tower unaccessed |
| COMP-01/03, LIB-02, REC-01 | Independent v2 reader review then separate single G1 authority | Authored proof only; actual G1 unselected |
| PRICE-01 | Approved mandatory pricing access and qualification | HOLD; no provider activation |
| E-1/2/4/5 | Remaining operational evidence or explicit exceptions | HOLD; retain supported E-4 evidence |
| E-3/E-6 | Preserve accepted exception limits | No expansion |
| N-1 | Optional notifications | Deferred |
| Full security/production/public v1 | All mandatory gates and explicit final acceptance/deployment authority | HOLD |

No correspondence, provider request, PR/merge/release or actual operation follows this checkpoint's publication. Stop for independent review.
