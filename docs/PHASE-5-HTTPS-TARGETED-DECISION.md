# Targeted native HTTPS decision — connected-preview launch HOLD

December 9, 2026 Eastern. Accepted **d8f1f06** is bounded feasibility evidence, not connected-preview acceptance. One authorized trusted-terminal read and cached package review completed. **Ingress/routing and package-hook coverage remain INCOMPLETE; no launch is proposed for execution.** [Reviewable proxy/unit/ownership/trust design](phase-5-https-targeted-decision/PROXY-UNIT-REVIEW.md) and [sanitized results](phase-5-https-targeted-decision/validation.json) form this decision package. All exact addresses, hostname, paths, bindings, commands and raw captures remain local.

## 1. Read-only result and meaningful packet-path findings

The normal-user launcher verified exact inspector bytes/tool identities, explained scope, obtained the fresh read-only window, then used trusted-terminal `sudo -v` and hash-bound `sudo -n` system Python. No password capture/root staging directory/host writes, application/database access, packet probe, counter reset or firewall check/load occurred. Executed bytes, scope, receipt and every prior record are retained unchanged.

Measured: **80 commands**, **47,016 raw command-output bytes**, approximately**0.095seconds inspector-active time**. Within the declared80-command/90-second/32KiB-per-command/256KiB-total caps, the traversal hit native32-chain/depth4 and compatibility limits, then exhausted command count. The inspector's ordering did not reserve routing/IPv6 work before traversal. This is an inspector coverage limitation, not a host/network failure. The74 gap entries group into three repeated cap categories, not74 independent control failures. No rerun/bound expansion was performed.

| Saved evidence | Observed result / inference limit |
| --- | --- |
| Native inventory |100 chains,17 relevant base hooks;32 chains/90 rules captured. Only3 base hooks' rules captured: IPv4 INPUT/FORWARD priority0 DROP, OUTPUT priority0 ACCEPT. Fourteen other native base chains' rules missing. |
| IPv4 host ingress | Saved INPUT reaches VPN filtering/accept before UFW. UFW-before accepts loopback and RELATED/ESTABLISHED before user rules. Captured user rules contain no443/backend-port permit. New ordinary LAN TCP443 would meet no such permit in this saved filter path; uninspected transforms mean this is not end-to-end reachability proof. |
| Compatibility and marks |47 IPv4 compatibility calls cover portions of nft-backed and legacy views. VPN forwarding MARK/mark-based ACCEPT and existing runtime-forwarding chains are present. Legacy default ACCEPT does not override a later nft DROP or prove the host unfiltered. Native xt conntrack/address-type/multiport expressions require the corresponding decoded view; empty native summaries are not semantic equality. |
| Missing paths | IPv6 INPUT/OUTPUT/FORWARD rules, relevant NAT/PREROUTING/OUTPUT/POSTROUTING and mangle/raw rules remain incomplete. Some IPv4 legacy portions were read; that does not establish the unread nft-backed/IPv6 paths. No policy-table route command executed before the cap; previous policy-table references remain historical. |
| Runner and IPv6 | Selected capture did not establish restricted-runner isolation, IPv6 bypass/translation or client return paths. No label match or lack of observed listener establishes their absence. No chain/rule, namespace, route, mark or unrelated protection was changed. |

Current observations are not asserted equal to earlier snapshots. No client binding is known and no active connection/route-to-client probe occurred. A private missing-evidence manifest identifies the14 known unqueried native base chains and exact previously referenced routing tables. Any future supplement needs separate authority, routing/IPv6 budget reserved first and only the specific still-missing paths; do not repeat the whole inspection or widen searches automatically.

## 2. Exact proposed package decision — metadata, not verified payload

**Recommend explicit Arch `extra/nginx 1.30.8-1`, x86_64**, subject to owner repository choice and payload/hook/security review. The cached query also lists the higher-priority CachyOS-optimized `cachyos-extra-v3/nginx 1.30.8-1.1`, x86_64_v3. These are distinct builds, not interchangeable identities. The print probes evaluated explicit `extra/nginx`; they do not establish the default optimized build's transaction or signer. Selecting the Arch build is a proposed explicit repository choice, not an unnoticed fallback.

The [official Arch page](https://archlinux.org/packages/extra/x86_64/nginx/) agrees on1.30.8-1 and lists six runtime dependencies: glibc, pcre2, zlib, OpenSSL, mailcap and libxcrypt. Installed dependency metadata satisfied them, including the existing zlib-compatible provider. Both cached `-Sp` and cached full-upgrade `-Sup` **print-only** plans returned exactly:

```text
extra/nginx 1.30.8-1
nginx-1.30.8-1-x86_64.pkg.tar.zst
674537 bytes; x86_64; one new package; no other target in either cached plan
```

Repository DB mtime was December8,2026 20:09:59UTC; it was not refreshed and its signature sidecar was absent. The metadata reports SHA256/signature validation expectations; no package bytes/signature were retrieved or verified. Global effective policy requires trusted package signatures, with optional trusted database signatures; the explicit extra override query was empty, consistent with [inherited policy](https://man.archlinux.org/man/pacman.conf.5.en). No keyring, keys or trust settings were inspected/changed. Require the exact package digest and valid trusted Arch maintainer signature at future acquisition; never relax policy, import arbitrary keys or equate a cached hash with verified contents.

**Hooks/effects incomplete:** cached file metadata is unavailable; the64-entry local hook-directory cap was reached. No absence-of-hooks conclusion follows. Package `.INSTALL`, full payload/file list, effective multi-trigger/negative-target hook precedence and helper scripts are unverified. Potential package-owned config/unit/log/cache/helper effects and systemd/sysusers/tmpfiles/cache hooks must be enumerated before installation, not asserted harmless or suppressed. Upstream packaging/file-list web retrieval was unavailable; it was not bypassed. [ALPM documentation](https://man.archlinux.org/man/alpm-hooks.5) confirms package/path trigger matching and higher-directory overrides, so zero captured matches is not a safety result.

**Minimum next package action:** separately approve bounded retrieval of the exact archive+detached signature into private staging, verify digest/signature/provenance and inspect archive metadata/scripts/units/helpers without execution. Also approve only the exact relevant installed-hook metadata reads once the file list identifies triggers; preserve current caps/results. This grants no installation/refresh/upgrade. A later consistent installation decision must use reviewed current full-transaction metadata; do not run `-Sy` followed by a selective install, hold back required dependencies, disable hooks/signatures or substitute another runtime. A future `-Syu extra/nginx` can differ from this cached one-package projection; any changed target/version/effect stops for review. No install command is approved now.

The [nginx primary advisory table](https://nginx.org/en/security_advisories.html) places1.30.8 at the TLS-early-data CPU issue fix boundary; earlier1.30.7 resolves listed resolver/HTTP2/HTTP3 defects. Proposed config disables early data/HTTP2/HTTP3/resolver/mail/stream and uses a dedicated certificate, but build/link/payload and retained ALPACA/cross-protocol concerns still require scope-specific review. Reuse valid application native TLS/dependency evidence; exact proxy runtime acceptance is separate. No waiver, package change or advisory deadline arose.

## 3. Proposed connected setup, stop authority and mutations

Reuse the completed synthetic instance and implementing application **f28b1f9**, with a separate HTTPS-mode configuration and existing unchanged native runtime evidence. Preserve original configuration/state/receipts; no copy/reset/reimport, credential entry or worker. [Inert native proxy text and unit properties](phase-5-https-targeted-decision/PROXY-UNIT-REVIEW.md) bind one private IPv4:443 to the loopback backend, exact dedicated origin/proxy headers, two client /32s, local assets and no IPv6 socket families. No actual configuration was created.

Use existing systemd rather than another privileged controller: an unprivileged pipe writer held only by the owner handoff, a standard `cat` lease service, and app/proxy services bound to lease/app with independent2700-second deadlines. **Closing the owner writer is the noninteractive stop authority**, using kernel EOF and system-manager dependencies; no shutdown password, polkit/sudoers grant or custom privileged daemon. Source-defined FD ownership and exact unit/property bindings still need preparation/review; platform behavior has not been rehearsed. No unit/startup entrypoint has been activated.

| Proposed mutation, only after approval | Ownership / failure / rollback |
| --- | --- |
| Exact reviewed package transaction | Preserve existing packages/runtime; enumerate scripts/hooks first; no automatic start/enable. Removal/downgrade is separate authority. |
| New private HTTPS/proxy/TLS/audit objects and3 transient units | Unique task ownership and create-only names; owner UID, proxy bind capability only, no persistent unit/reload/admin grant. Close lease on partial failure/cancel/disconnect/deadline; check exact cgroups/listeners; retain records. |
| Earlier owned endpoint guard and two exact later allows | Required because VPN/established accepts precede user rules. No final kernel batch/priority acceptance until missing paths resolved. Preserve unrelated/runner rules. Retain guards while exposure might remain; no flush/reset/recovery. |
| One private DNS A record, one task CA/leaf and two-client trust | Owner authority/collision check first; no AAAA/public ingress. CA key encrypted/offline/separate; leaf0600 in0700 task storage. Retain material/audit for review; disposal/removal only of exact owned objects on separate authority. |

Proposed CA30days/leaf48hours/session45minutes. A CA trust anchor can authorize other names; a single-host leaf does not constrain that trust. Owner must approve actual OS/browser trust scope. Preserve one-year application HSTS: after CA removal or leaf expiry, the dedicated origin can remain HTTPS-only/unusable; never promise HTTP fallback or silently clear unrelated browser trust. No key/certificate generation or private-key inspection occurred.

## 4. One owner-input checklist and exact approval boundary

- [ ] Laptop OS/version and browser/version.
- [ ] Phone OS/version and browser/version.
- [ ] Two client IPv4 bindings/reservations; identify an explicitly authorized disallowed source for the negative check, or retain that check as a gap.
- [ ] Dedicated hostname and owner-controlled LAN DNS authority/collision decision.
- [ ] Exact certificate-trust changes/scope, signing-key custody and later removal/retention choices.

Before **preparation**: review missing-read scope, exact repository/archive/hook transaction, owner inputs, certificate scope and inert config/unit/network/rollback artifacts; separately authorize any acquisition or object creation. Before **launch**: close relevant ingress/IPv6/return-path and package/stop-binding gaps, verify exact current inputs/collisions, approve exact mutations, then obtain a finite connected-window confirmation. No rehearsal/creation/execution authority is inferred from this report.

Minimum future client cases are listed in the linked design: ordinary trusted HTTPS/login on both devices; one explicitly authorized synthetic write/readback and same-origin/HTMX success; unauthenticated/Host/Origin/forwarding/CSRF denial without mutation; one authorized disallowed source and direct-backend/unintended-IPv6 denial; then lease-triggered shutdown with actual unit/cgroup/listener proof. No probe was run. Do not use an arbitrary public endpoint or repeat the full desktop walkthrough.

Authentication, profile authorization, TLS/cookies, Host/Origin/CSRF, ingress, privacy and shutdown are required for this **bounded synthetic connected test**. Personal import, permitted sync, restart/failed-sync/local-edit/last-known-good preservation, degraded health, backup restore and independent key recovery remain daily-use requirements, not unrelated blockers for this test. Public-v1 retailer pricing/comparable history/ordinary compatibility permissions and all security/release HOLDs remain. Mojito first-start NO-GO, NE-1A INCOMPLETE, NE-1B unauthorized, G1 spent/unselected and Tower unapproved remain unchanged. No installation, trust/DNS/firewall mutation, runtime replacement, launch, provider activation, PR/merge/release. Publish once with normal hosted checks; stop for review.
