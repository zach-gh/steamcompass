# Native HTTPS preparation — installation and launch HOLD

December 9, 2026 Eastern. Base checkpoint **0a559fca4429979cff48fb438bf386babad65019** was accepted as partial evidence. This checkpoint completes the authorized supplement, exact archive acquisition/static review and authored lifetime preparation. It does **not** authorize installation or connected-preview execution.

[Exact inert proposals](phase-5-https-preparation/EXECUTION-REVIEW.md) · [machine-readable results](phase-5-https-preparation/validation.json) · [signed vendor payload inventory](phase-5-https-preparation/vendor-payload.json) · [closed unit/FD implementation](../tools/native_https_lifetime.py) · [authored regressions](../tests/test_native_https_lifetime.py).

## Observed supplement and remaining semantic evidence

The operator completed the hash-bound inspector in the trusted terminal. Reviewed bytes/tool pins/operands remained bound; no root execution directory, application/database access, runtime execution, active probe, counter reset or kernel transaction occurred. Exact identities and captures stay private. Original executed records and both earlier inspections remain unchanged.

**83 commands, 29,873 captured bytes, 0.098 seconds inspector-active time**: within160 commands/120 seconds/32KiB per command/1MiB aggregate. Routing/IPv6 commands ran first, then all14 previously unread native bases, then only fixed relevant references. No output/time cap was exhausted. The saved inspector result remains **INCOMPLETE**: the IPv4 default-table read returned2 with the kernel's explicit “FIB table does not exist.” That establishes reported absence of this table, not a permissions failure or a populated default table. It does not change the saved result to PASS.

Manual semantic review found a separate collector omission: five IPv4 bases contain opaque native `xt` expressions, and their already-listed decoded compatibility views were not enqueued. Their addrtype/MASQUERADE/CONNMARK arguments cannot be inferred from IPv6. Exact missing reads, requiring future authority, are:

```text
/usr/bin/iptables-nft -w 2 -t nat -S POSTROUTING
/usr/bin/iptables-nft -w 2 -t nat -S PREROUTING
/usr/bin/iptables-nft -w 2 -t nat -S OUTPUT
/usr/bin/iptables-nft -w 2 -t mangle -S PREROUTING
/usr/bin/iptables-nft -w 2 -t mangle -S OUTPUT
```

No automatic retry/supplement was made. These five views, rather than a repeated traversal, are the precise remaining packet-semantic evidence request.

| Captured fact | Meaning and limit |
| --- | --- |
| IPv6 native INPUT/FORWARD priority0 DROP; OUTPUT0 ACCEPT; nft and legacy compatibility captured | Legacy ACCEPT does not override native DROP. Filter policy alone is not IPv6 exposure proof. |
| IPv4/IPv6 NAT PREROUTING/OUTPUT−100, POSTROUTING100; mangle PREROUTING/route OUTPUT−150; IPv4 raw PREROUTING−300 | Proposed endpoint guard precedes captured transformations. Five decoded IPv4 base views remain missing; earlier transformation/alternate path absence is not proved globally. |
| Decoded IPv6 restore/save connmark and VPN forward MARK/marked ACCEPT; VPN MASQUERADE | Retain these transformations/accepts. Do not assume unmarked paths or late UFW denial suffices. |
| IPv4 runtime child has unrelated port8000 DNAT; IPv6 runtime NAT child empty | No443/backend-port DNAT/REDIRECT/TPROXY appeared in decoded views. Opaque arguments and uninspected paths prevent a universal absence claim. |
| IPv4 main has a physical default/selected connected LAN; VPN table has4 entries, no default or selected-LAN overlap | For future clients actually on that LAN, unmarked VPN lookup misses then main connected routing applies; VPN-marked traffic tries main first. Client bindings remain unknown; no route mutation is proposed or reachability demonstrated. |
| IPv6 main8 entries, no default; VPN2 entries, no default; default table empty | No IPv6 preview listener is proposed. Absence of an AAAA record is insufficient protection. |

Policy ordering in both families is local, VPN-marked main/default/unreachable, VPN table, then main (IPv4 additionally default). Detailed address/table operands remain private. The **earlier** IPv4 INPUT capture showed VPN acceptance before UFW and loopback/RELATED-ESTABLISHED before user rules. That capture was deliberately not repeated; no current equality assertion is made. Existing runner filtering/forwarding/marks are preserved; this limited inspection does not globally requalify runner isolation, other namespaces, TC/BPF/offload or all packet paths. A later review must decide whether any specific unresolved path can affect this endpoint before requesting another observation.

## Exact trusted archive and static effects

The explicit selection is **Arch extra/nginx1.30.8-1 x86_64**, not CachyOS's distinct optimized build. Cached metadata/digest and detached-signature identity were bound before the only two HTTPS retrievals: [official archive](https://archive.archlinux.org/packages/n/nginx/nginx-1.30.8-1-x86_64.pkg.tar.zst) and its `.sig`. Archive674,537bytes; SHA256:

```text
c9907b9f93d41288c2e5334a77958852f0e641c88276db07de70d7384167299b
```

Trusted-terminal verification returned **PASS_EXISTING_TRUSTED_SIGNER**: exactly one valid signature, accepted existing Arch signer/trust, matching cached packager provenance, no bad/expired/revoked/untrusted status. Archive/signature and public keyring/trust metadata identities were unchanged before/after. Existing GPG used no key retrieval/import, agent activation, trust update, random-seed write or policy change; no private key was read. The earlier acquisition receipt's pending-trust result is preserved, supplemented by this later verification rather than rewritten.

Static archive result:50 members,1,783,816expanded bytes;47 installation paths including directories and3 metadata members. Complete path/mode/owner/size inventory is linked above. No `.INSTALL`, install-script declaration, links, setuid/setgid or capability headers. Nine backup configuration paths; one vendor nginx.service; no socket/timer/sysusers/tmpfiles payload. ELF inspection finds x86_64 PIE, immediate binding, non-executable stack, no RWX segment/RPATH. Linked libraries: libcrypt.so.2, libpcre2-8.so.0, libssl.so.4, libcrypto.so.4, libz.so.1, libc.so.6. No archive executable/helper was run, extracted to live configuration, or examined using `ldd`.

Payload declares six dependencies: glibc, pcre2, zlib, openssl, mailcap, libxcrypt; cached installed metadata satisfied them (existing zlib-compatible provider). Cached one-package plans are historical projections, **not continuing installation authority**.

Effective ALPM matching reviewed69 definitions/68 effective names across the two configured hook directories:6 multi-trigger,3 negative-target,0 negative-only,1 higher-directory override. All matching definitions stayed identical across bounded closure review. Repeat triggers are ORed, ordered positive/negative targets and basename precedence considered; eight authored matching cases passed. This is static analysis, not execution of libalpm. [ALPM's documented semantics](https://man.archlinux.org/man/alpm-hooks.5) govern the actual future transaction.

| Actual matching hook | Inspected effect / unresolved implication |
| --- | --- |
|05-snap-pac-pre.hook|Pre-transaction snap-pac pre; NeedsTargets/AbortOnFail. Helper reads snapshot policy and invokes parent-command inspection/Snapper, writes temporary snapshot-number state. It does not check Snapper subprocess exit status: hook success alone is not snapshot proof.|
|10-limine-snapper-lock.hook|Pre-transaction lock/unlock and literal mutex library. Global boot-partition coordination, default30s flock; open-failure branch can remove/reopen the lock file. Timeout is not fail-closed: caller lacks set-e and hook lacks AbortOnFail. Not exclusive-window proof.|
|30-systemd-daemon-reload-system.hook|Post-transaction systemd-hook daemon-reload-system; chroot/booted checks then system-manager reload. Global reload/generator effects possible. No matching restart/enqueue/sysusers/tmpfiles branch.|
|zz-snap-pac-post.hook|Post-transaction snapshot pairing/temporary-state removal through snap-pac post. Same unchecked subprocess-status limitation.|

Selected helper/literal library text was inspected without execution. Binary leaves were bound by installed package ownership, not run: snap-pac3.0.1-3, limine-snapper-sync1.33.1-1, systemd262.2-1, snapper0.13.2-2.1, procps-ng4.0.7-1.1, util-linux2.42.4-1.1. No lock was acquired or snapshot/boot entry inspected. `/etc/snap-pac.ini` and `/etc/conf.d/snapper` were **not** read; exact configured snapshot targets/boot coordination remain an installation-policy decision. No hook suppression is proposed.

Vendor nginx.service is root-default Type=forking, PIDFile=/run/nginx.pid, ExecStart=/usr/bin/nginx, reload via nginx -s reload, Restart=on-failure, KillMode=mixed, SIGQUIT/5s, WantedBy=multi-user.target. It is **not** the proposed preview service. Future installation preparation should review create-only runtime inhibition of this exact vendor unit, checking absence/inactivity/collisions first; no mask was created now.

Proposed installation transaction is exactly the signed archive above, its47 destinations/9 backup paths, package database/log updates, and all four normal hooks/global effects. Require a new explicit consistent transaction decision and fresh package/dependency/conflict/no-start plan before execution. If any additional package/version/effect is required, stop for review. No `-Sy` selective workaround, local-archive partial-upgrade bypass, dependency/signature/hook skipping, overwrite, repository/key change or automatic removal/downgrade. This document supplies no install command authority.

## Authored lifetime evidence and security disposition

The linked code renders exact three-service argv/properties and FD bindings with **real native entrypoints unconditionally closed**. Sole owner writer, close-on-exec/no inherited writers, immutable deadline, serialized stop/submission and per-role create-only admission prevent modeled expired-lease reactivation/late submissions. Standard mkdir admission remains after service GC; rate limits alone are not durable exclusion. No fourth privileged controller/framework was added.

**14 targeted nonroot authored tests passed**, covering pipe leak negative control, owner exit/EOF, cancellation/disconnect, expiry between checks/submissions, independent deadline, partial submission, queued dependency restart denial and start/stop races. Eight static hook matching cases also passed. An initial authored deadline fixture used less than one second, conflicting with the deliberately floored unit budget; that failure was retained privately and the fixture corrected. These are scratch cat/mkdir/idle-Python adapters, **not native systemd, proxy, application, firewall or privileged qualification**. Native pipe relay, queued-job ordering, dependency stops, effective capabilities and strict final unit/listener closure remain unexecuted. No instantaneous zero-packet disconnect guarantee is claimed.

Application stays implementing **f28b1f922926462e258f337b0dc1b61317780cff**, tree **3560d631ec0e540677a4bdf8dfc023bc2b69d25e**, existing noneditable CPython3.14.10. No installed runtime/source/assets/dependency input or retained preview state was changed; previous runtime/UI/shutdown evidence is reused. All1,336 historical application test identities remain;14 new authored identities are added. No redundant local full-suite/preview run. Normal unchanged hosted workflow runs once on publication; it does not accept ingress/native operation. Its result must be read at this checkpoint's immutable Actions run, not inferred from this document.

[nginx primary advisories](https://nginx.org/en/security_advisories.html) place1.30.8 at the TLS early-data CPU defect fix boundary;1.30.7 fixed earlier listed resolver/HTTP2/HTTP3 defects. Proposed config disables those unused paths, early data, mail/stream and external resolver/upstreams. Static libssl.so.4 linkage matches the existing OpenSSL4.1 family, not proof of safe function reachability; [OpenSSL's4.1 advisory record](https://openssl-library.org/news/vulnerabilities-4.1/index.html) and installed4.1.1 remain scope-specific inputs. [Arch still tracks ALPACA](https://security.archlinux.org/package/nginx): use a dedicated certificate/origin with no cross-protocol certificate reuse; do not suppress the finding. **Refreshed primary table adds six findings with fixed stable version1.30.9, beyond the reviewed1.30.8 archive:**

| Finding | Exact proposed-path disposition |
| --- | --- |
|CVE-2026-137663, request-body discard use-after-free|Body/form rejection paths are plausible in this proxy; reachability/mitigation unverified. Open operational blocker.|
|CVE-2026-141128, TLS1.3 keepalive segmentation fault|TLS1.3 and keepalive are enabled in the proposal; disabling early data does not establish mitigation. Open operational blocker.|
|CVE-2026-141132, underscores_in_headers overflow|Proposal does not enable underscores_in_headers; absence of activation is a configuration assumption, not whole-binary qualification.|
|CVE-2026-141133, document_root disclosure|Proposal does not intentionally use that variable/serve vendor content; unverified whether default/error handling is excluded. Retain finding.|
|CVE-2026-141135, HTTP3/OCSP use-after-free|Neither HTTP3 nor OCSP is configured; conditional path exclusion, no general package waiver.|
|CVE-2026-141138, MP4 module overflow|No MP4 location/content is proposed; conditional path exclusion, compiled-module reachability unverified.|

The linked nginx primary index supplies affected/fixed ranges; linked F5 detail pages returned only loading/CSS errors. Do not invent function-level reachability or dates from unavailable details. **Recommend remediation review of an official fixed compatible package before operation**, rather than a narrow waiver for potentially relevant body/TLS paths. The cached Arch page still lists1.30.8-1: no fixed Arch payload/provenance/compatible full transaction was verified. Minimum next package decision is separate authority for refreshed official availability/consistent transaction review; no refresh, acquisition of another build or installation occurred. The authorized1.30.8 static review remains valid evidence, not an install recommendation. Static hardening and green application CI are not a native proxy waiver. Reassess relevant package/config/advisory inputs immediately before a separately authorized execution; **no advisory acceptance deadline/waiver is active**.

## Blockers, next decisions and acceptance boundary

| Blocker | Evidence delivered / exact next decision |
| --- | --- |
|Packet semantics incomplete|Review/authorize only the five decoded views above if needed; decide any endpoint-relevant residual path explicitly. No whole-inspection rerun.|
|Operational advisories|Six primary1.30.9 fix-boundary findings remain against1.30.8; body/TLS paths potentially applicable. Prefer official fixed-package review; no waiver/substitution. See applicability table above.|
|Global install effects|Accept the normal snapshot/boot-lock/reload effects as configured, or authorize narrowly bounded policy reads of the two named files/necessary coordination metadata. New consistent transaction/no-start approval remains mandatory.|
|Client/DNS/trust identities unset|One checklist: laptop OS/browser; phone OS/browser; two client IPv4 bindings; authorized disallowed source; dedicated hostname/DNS authority; CA trust scope, signing-key custody and removal/retention. No arbitrary endpoint/device selection.|
|Native lifetime/proxy controls unexecuted|Review exact FD/unit/marker/config/guard proposal and decide separately bounded native verification/launch scope. Authored adapter PASS cannot close this.|
|Preparation/execution absent|Approve exact private objects, package/normal hooks, certificate/trust/DNS/guard/allows and finite connected window separately; no approval is requested or inferred by publication.|

Required bounded-preview controls map to SEC-03 authentication, SEC-04 profile authorization, SEC-06 HTTPS/Host/Origin/CSRF/cookies/ingress, SEC-07 supply chain and SEC-08 privacy and NFR-06 protection; these preparations grant no full SEC-01–09 or release acceptance. Daily-use personal import/permitted sync/restart/failed-sync/local-edit preservation/degraded health/backup restore/independent key recovery stay separately mandatory and are not unrelated blockers for this synthetic test. Public pricing/comparable history/ordinary compatibility permissions and release/security HOLDs remain. Mojito first-start NO-GO, NE-1A INCOMPLETE, NE-1B unauthorized, spent/unselected G1 and Tower/provider HOLDs remain. All prior receipts/results/state/ledgers are preserved. No installation, launch, PR, merge or release. **Stop for independent review.**
