# Phase 5 actual C-1 acquisition and Docker package inspection

Maintainer independently accepts [2cc4f48](https://github.com/zach-gh/steamcompass/commit/2cc4f48916be9c8d18b7732ece1c073a27abde88), hosted47584693725, A-1 supported-case PASS_FINITE_OWNER_COMPARISON and RP-1 repository preparation. This continuation executed only the new finite C-1-acquire and nonprivileged local I-1A download/static inspection. **Full production/security and public v1 remain HOLD.** No reviewed implementation, dependency, migration, workflow or historical evidence changed.

## C-1-acquire — PASS_FINITE_VERIFIED_SOURCE

The unchanged exact2cc4f48 reviewed `qualification_entry.py cache-acquire` completed **one attempt, one confirmed bounded response, zero retries/redirects/resumptions/alternate-peer fallback**. One new private operational-purpose authority was consumed; the prior November qualification was not repeated or renewed. There was no HEAD/probe, alternative source, second archive request, population parse or derivative build.

[Runtime preflight](phase-5-c1-i1a-results/preflight.json), [actual execution/timing/resource statistic](phase-5-c1-i1a-results/acquisition-execution.json), [allowlisted result](phase-5-c1-i1a-results/acquisition-result.json), [ledger disposition](phase-5-c1-i1a-results/acquisition-ledger.json), [retained source verification](phase-5-c1-i1a-results/retained-source.json).

Fresh clean-tree preflight regenerated complete executable/lock/runtime identity at exact2cc4f48 in the intended locked noneditable Python3.14.10 environment, including installed source equality, RECORD integrity, interpreter/stdlib/native libraries, core-dump disablement and protected local filesystem/root. It created no reservation/request. One fresh create-exclusive0600 approval in a new0700 root bound exact identity/template/source/destination/limits, fresh private authorization ID and one-hour expiry; no Steam identity/key/credential was involved. Authority was exclusively durably consumed and request intent fsynced before DNS/TLS.

Exact sole source remained the immutable November commit/archive in the [unchanged approved acquisition template](../examples/qualification/c-1-acquire.approval.json.template). Reviewed fixed verified TLS/public-peer/no-proxy/no-session-key-log transport and independent native watchdog remained unchanged. Bounds96MiB compressed/600MiB expanded/550MiB member/1GiB RSS, at least6GiB free,600s request/900s operation remained enforced.

The accepted HTTP200 transfer produced exactly72,586,929 compressed bytes matching both pinned SHA256 and Git blob. Strict streaming decompression verified the regular reports_piiremoved.json member,536,876,505 bytes, permitted name/type, padding and zero trailer, without parsing report records. Create-only publication was fsynced and independently reopened/digest-checked by the runner; a separate postrun compressed length/SHA256/Git-blob readback also matched. No expanded/raw report member or derivative was retained.

Invocation:2026-12-06T00:17:54.761189–00:17:57.932652UTC (**December5,19:17 Eastern**),3.171475s monotonic wall time, runner exit0. Linux child ru_maxrss72,756KiB is the launcher's high-water statistic for the entry/watchdog descendants, not a combined simultaneous-process RSS or time series. Per-wire timing and exact expanded total/RSS trajectory were not separately captured and are not invented. No execution defect or unexpected source identity/member behavior was observed.

Three durable states: consumed, dispatch_intent1, complete(selection_enabled=false). Original private approval and ledger remain **permanently spent and retained**. R-1/S-1/A-1/prior November ledgers remain spent/untouched. Protected regular single-link0600 archive remains under its0700 acquisition parent solely for the separately authorized offline build; no acquisition-stage remnants remain. Successful retention is intentional, not incomplete failure cleanup. No raw archive/member, report record, private path, runtime fingerprint or authorization ID is public.

[Exact next C-1-build decision and recipient evidence](PHASE-5-C1-BUILD-DECISION.md) bind this retained source and actual retrieval-completion provenance. No actual build approval/reservation/store/derivative exists; recipient/source-review flags remain false pending separate maintainer acceptance. Source and method documentation verification used four anonymous small immutable documentation/code/lock requests, **no archive request**. Historical report freshness/cutoff is unchanged by today's retrieval.

## I-1A — five signed-metadata-bound packages verified, no execution

All activity was on the inspection workstation in a new owner-only local staging root, without sudo package tools, installation or Mojito access. No repository configuration/index was changed on either host by I-1A. Exactly five approved debs totaling**83,370,396 bytes** were retained temporarily for separate installation review. Extracted regular files remain nonexecutable0600; paths were normalized/checked, device/FIFO/traversal entries rejected, symlinks/hardlinks inventoried but never materialized, lengths/expanded bytes/file counts bounded. No downloaded maintainer script, daemon, CLI/plugin or extracted init script ran.

[Complete provenance/length/hash evidence](phase-5-c1-i1a-results/package-provenance.json): verified HTTPS public key matched the approved primary fingerprint; gpgv validated InRelease under that key; its signed SHA256/length validated the exact stable/amd64 Packages.gz; each exact version/Filename/Size/SHA256 and dependency relationship matched RP-1; each package was length/hash verified and independently reopened after fsync. Public integrity values are grouped hex; concatenate spaces for verification. This is complete signed-metadata provenance, not an individual detached deb signature or reproducible-build proof.

Exactly eight bounded HTTPS GETs: public key, InRelease, hash-bound Packages.gz and five packages; zero retries/redirects or extra dependencies. Signed release Date was December4,2026; suite resolute/amd64/stable matched. No signed Valid-Until field was present: the local check rejected future or older-than31-day Date, without inventing a repository expiry guarantee. No general apt update, package-cache cleanup or unrelated repository operation occurred.

| Package | Exact version | Verified bytes |
|---|---|---:|
|docker-ce|5:29.10.1-1~ubuntu.26.04~resolute|24,988,276|
|docker-ce-cli|5:29.10.1-1~ubuntu.26.04~resolute|8,613,740|
|containerd.io|2.4.2-4~ubuntu.26.04~resolute|23,267,508|
|docker-buildx-plugin|0.39.1-1~ubuntu.26.04~resolute|18,004,300|
|docker-compose-plugin|5.8.1-1~ubuntu.26.04~resolute|8,496,572|

### Bundled components and advisory disposition

[Static component evidence](phase-5-c1-i1a-results/components.json) decodes Go build metadata without execution. All nine inspected Go ELF binaries declare Go1.27.4. containerd/ctr/shim declare containerd2.4.2; runc declares1.5.3. Engine embeds BuildKit0.35.1; Buildx0.39.1 also links0.35.1. Compose5.8.1 instead links **BuildKit0.33.1**. Non-Go docker-init has static Tini0.19.0/de40ad0 banner; this is not a runtime version execution or exhaustive component SBOM.

runc1.5.3 is a patched version for the November checkpoint/restore host-bind issue. Go1.27.4 includes the published November security fixes. The accepted Engine29.10.1/containerd2.4.2/Buildx0.39.1/Compose5.8.1 advisory review remains relevant to these now-verified bytes, with no generic security clearance inferred. [runc advisory](https://github.com/opencontainers/runc/security/advisories/GHSA-g2c3-j8g3-7gpw), [Go release history](https://go.dev/doc/devel/release), [prior candidate review](PHASE-5-A1-RP1-RESULTS.md).

**Material review blocker:** Compose's linked BuildKit0.33.1 lies within the module-version ranges for Git-resolver panic (fixed0.34.2+) and out-of-state xattr (fixed0.34.1+). Engine/Buildx's0.35.1 is above those fixes. The cited failures concern BuildKit daemon/control behavior, while the sampled Compose binary contains client markers and no sampled source/git, control, llbsolver or buildkitd markers. This supports a potential client-only nonapplicability interpretation but is **not complete reachability proof**. Do not label Compose exploitable solely from a module version, or clear it solely from absent strings. Hold I-1B pending independent exact-byte advisory-applicability acceptance or a separately approved revised candidate. No substitution/download/installation followed this finding. [Git-resolver advisory](https://github.com/moby/buildkit/security/advisories/GHSA-2fqp-xg6f-v7gj), [xattr advisory](https://github.com/moby/buildkit/security/advisories/GHSA-w26x-xg27-7qjc).

No vulnerability scanner suppression, accepted application-image CVE renewal or production acceptance follows. No exhaustive vulnerable-function analysis of every Go dependency/Tini component was performed. Actual production-candidate audit remains required.

### Maintainer scripts, privileges and vendor startup paths

[Control/script/conffile inventory with hashes](phase-5-c1-i1a-results/control-inventory.json), [actual unit configuration](phase-5-c1-i1a-results/vendor-units.json). All control metadata, preinst/postinst/prerm/postrm where present, triggers and service/socket files were inspected statically. CLI/Buildx/Compose have no maintainer scripts; no package had an explicit triggers file. This does not prove unrelated installed dpkg file triggers would be absent during a later transaction. No setuid/setgid payload entries were observed.

- containerd postinst calls deb-systemd-helper unmask/enable/update-state, systemctl daemon-reload and deb-systemd-invoke start on first configuration/restart on later configuration. prerm uses policy-aware stop; postrm reloads and purges helper state only in its relevant modes.
- Docker first configure creates system docker group if absent; it does not add an interactive user. It registers SysV defaults and uses invoke-rc.d --skip-systemd-native for start/restart; it separately enables docker.service/socket, reloads systemd and uses deb-systemd-invoke start/restart. preinst/prerm/postrm include legacy-conffile/SysV/helper cleanup paths. No direct dockerd execution was found in maintainer scripts; the payload SysV init script can execute dockerd via start-stop-daemon if independently invoked, so do not call it as an inspection/test step.
- Docker postinst conditionally creates an AppArmor local include and runs apparmor_parser if an existing Docker profile is present. This package ships no such profile. Existing host profile state was not read by I-1A; stop on that collision before any later install rather than assuming policy-rc.d blocks AppArmor. Group creation, enablement, daemon-reload, conffile migration and dpkg triggers also sit outside service-start inhibition.

The packaged service paths use policy-aware wrappers; this is a static assessment, **not an executed inhibition proof on Mojito**. Helper source preserves administrator masks without its own masked-state marker, but the actual installed Ubuntu helper/version/collisions must be checked under the next separate scope. [Debian helper source](https://sources.debian.org/src/init-system-helpers/1.69%2Bnmu3/script/deb-systemd-helper/), [deb-systemd-invoke policy behavior](https://manpages.debian.org/testing/init-system-helpers/deb-systemd-invoke.1p.en.html).

Engine ExecStart is `/usr/bin/dockerd -H fd:// --containerd=/run/containerd/containerd.sock`, requires docker.socket and wants containerd.service. The socket listens only on `/run/docker.sock` but defaults to **root:docker0660**, requiring the separately proposed root:root0600 drop-in before any activation. Containerd runs `/usr/bin/containerd`, has an overlay-modprobe pre-start and defaults configuration with CRI disabled. Docker ships `/etc/default/docker` and `/etc/init.d/docker`; containerd ships `/etc/containerd/config.toml`. Vendor units can restart daemons and set permissive core limits; no service ran here and finite acquisition's core-dump protection is separate.

The inspected dockerd contains the no-start validate-help/success strings and intended firewall/forwarding option strings. [Official no-start validation](https://docs.docker.com/reference/cli/dockerd/) corroborates the interface. Static availability does not validate this host/config: no extracted `--help`, `--version` or `--validate` execution occurred. The exact attempted immutable upstream source path returned404; no source-level validation claim is substituted for the actual payload evidence.

## Exact next I-1B decision and remaining gates

[Controlled installation/startup-inhibition proposal](PHASE-5-I1B-INSTALL-DECISION.md) supplies exact package/local-file command forms, collision checks, temporary policy101 plus stronger persistent unit-specific administrator masks, reboot-safe retention, root-only socket, expected group/helper/AppArmor effects, partial-install recovery and explicit stop gates. **It remains unexecuted and blocked for independent advisory/startup-effects review.** No new Mojito reads, cache access, privilege, transfer, directory, package/group/service/socket/daemon/sysctl/firewall/network change or deployment occurred in this continuation. RP-1's retained repository is unchanged.

| Acceptance IDs | Actual evidence and remaining gate |
|---|---|
|COMP-01/03, NFR-04/06, SEC-05/08 / C-1|Exact finite operational acquisition and protected retention; no offline build, actual derivative, recipient acceptance, selection or activation|
|OPS-01, NFR-07, SEC-01/06/07/09 / I-1A|Five package bytes/signed provenance/static inspection; Compose linked-module review, actual host helper/collision/inhibition and installation/first startup/network/ingress/recovery remain gated|
|LIB-03 / E-4|Maintainer accepts actual A-1 supported-case technical evidence; recurring rights/cache/sync/activation and unobserved unsupported/private outcomes remain outstanding, no replacement calls|
|LIB-01 / S-1, REV-01 / R-1|Accepted finite evidence/spent ledgers preserved; no ongoing provider authority|
|PRICE-01 / conditional providers|Mandatory pricing HOLD; no ITAD request/inquiry sending/CheapShark substitution/correspondence; E-3/E-6 accepted, remaining E-1/2/4/5 obligations unchanged; N-1 deferred|

Exact-image eleven-CVE applicability acceptance remains limited to its accepted image through December12,2026 Eastern or earlier deployment/material change; actual production candidate must be re-audited. It does not cover the Compose dependency finding or grant SEC-07 acceptance. Mojito remains first deployment host and Unraid portability remains required.

## Evidence-only verification and stop

[Preservation](phase-5-c1-i1a-results/preservation.json):66 prior test-source/fixture files/all1179 regression identities,95 application/assets/migrationsv1–v21 files,52 tools, eight lock/container/workflow inputs and746 historical machine-readable/image artifacts unchanged against2cc4f48. Scoped checks cover public allowlists, source/ledger/request counts, timing/resource units, complete signed package chain and readback, control/unit/component consistency, redaction, documentation links, unapproved build state, offline secrets and diff. No full local synthetic engineering cycle was repeated. Normal unchanged hosted branch checks remain enabled; final exact published commit/run status accompanies the handoff.

Verified source and package bytes remain protected outside the checkout, with audit/control evidence retained. No credential, private source content/path or runtime/authorization fingerprint was published. Stop for independent review: no C-1-build, further Steam/archive request, provider activation, package installation/startup, firewall change, deployment, final PR, merge or release.
