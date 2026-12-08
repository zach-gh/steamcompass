# Operational advisory recommendation — no waiver or active deadline

December8,2026 Eastern. Recommendation: **prefer official vendor-bundle remediation before real Engine startup and retain HOLD until a fixed compatible bundle is verified**. Continue synthetic NE-1B preparation independently; it executes none of the installed runtime binaries. Narrow test acceptance is a separate explicit owner risk decision, not the default or a consequence of NE-1A completion.

## Primary availability findings

The [official Docker Ubuntu Resolute amd64 stable directory](https://download.docker.com/linux/ubuntu/dists/resolute/pool/stable/amd64/) currently lists containerd.io2.4.2-4 as its newest containerd bundle and Engine29.10.1 packages. No containerd.io2.4.3 entry was listed in that inspected directory. This is availability evidence from a vendor directory, **not signed-index membership, solver compatibility or payload qualification**. The raw Packages endpoint was not accessible through the research tool; no current signed APT candidate/dependency claim is made. No production apt query/update, package download, extraction, installation or substitution occurred.

Docker documents that [containerd/runc are bundled in containerd.io](https://docs.docker.com/engine/install/ubuntu/). Upstream containerd2.4.3 and runc1.6.0 releases are not automatically compatible official Docker packages. In particular, the [pinned upstream containerd2.4.3 default runc version](https://raw.githubusercontent.com/containerd/containerd/v2.4.3/script/setup/runc-version) is **v1.5.3**, so choosing that upstream containerd release does not establish a remediated runc. The old [Docker containerd-packaging repository](https://github.com/docker/containerd-packaging) says packaging moved; its defaults alone cannot prove current vendor payload contents. No arbitrary binary replacement, distro-mixed runc or suppression is proposed as an approved action.

Preserve [prior primary advisory/version/source findings](PHASE-5-FIRST-START-OPERATIONAL-ADVISORIES.md): installed static metadata declared Engine sys/user0.5.1, containerd0.4.1 and runc0.4.0. November CVE-2026-135844 matches latter two linked versions; June CVE-2026-61801 also matches runc. These are linked-module matches. Inspected containerd OCI user-file wrappers have regular-file/10MiB bounds; runc's inspected LookupUid path is container initialization when HOME is absent. Neither is whole-binary closure or demonstrated vulnerable-function execution at startup.

## Startup reachability and exact executable binding

Pinned Moby startup source NewDaemon→setupRuntimes→defaultV2ShimConfig invokes stock `runc features` metadata children (two stock aliases). Therefore the old no-runc-execution rationale is false for unmodified stock startup. This is source-demonstrated child invocation, not observed runtime execution or demonstrated reachability of the vulnerable user parser. NE-1A never invoked any installed runtime; NE-1B will use synthetic Python services only.

Concrete proposed future Engine-only test binding:

```ini
[Service]
Environment=PATH=/usr/sbin:/usr/bin
```

This would be an **additional reviewed temporary drop-in change**, not an action under this instruction. Bind the exact effective Engine environment and vendor ExecStart, root-controlled ancestry of both PATH directories, and absence of unapproved PATH/loader overrides. Stock child lookup must select the accepted canonical `/usr/bin/runc` with its exact reviewed package digest/inode immediately before startup. `/usr/sbin/runc` must be absent or resolve to that same accepted executable; otherwise refuse. Bind both lookups, not only the installed `/usr/bin/runc` file. The manager/default environment and every executable helper needed under this narrowed PATH must be separately qualified; no helper is executed or substituted to fill missing evidence now. Do not silently edit the already accepted daemon JSON to introduce an absolute runtime path. A different absolute-runtime configuration would require new configuration review/authorization.

These PATH candidate/effective-environment checks were not in the executed NE-1A scope and remain unobserved. NE-1A's Python/systemctl snapshot hashes do not establish runc selection, libc/loader closure or current runtime freshness. A valid expiry must cover source and executable bindings as well as package labels.

## Concrete alternatives and owner decisions

| Choice | Required owner decision and future evidence | Current disposition |
| --- | --- | --- |
| **Recommended: official remediation** | Authorize a separate metadata/signature/compatibility review when a fixed vendor bundle or documented backport becomes available. Then separately authorize exact acquisition/payload/script/Go-module/source review, no-start controlled installation and refreshed package/helper/config/mask/advisory prerequisites. Requalify changed bindings; do not start services as part of installation. | No fixed compatible official bundle verified now; retain HOLD, no download/install authority. |
| Narrow one-test exception | Explicitly accept the exact no-image/no-client/no-workload test, including stock runc features metadata children, unresolved global/indirect startup reachability, trusted-input assumptions, exact PATH/executable/loader/environment binding and finite guardian/guards. Preserve both module findings and residual risk; no SEC-07 or operational-production clearance. | No acceptance granted. Requires complete other startup gates, refreshed primary evidence and a NEW owner-approved absolute expiry before future execution. |
| Wait | Keep Engine masked/stopped while vendor package and missing prerequisite evidence are resolved; independently review synthetic VM work. | Current behavior; no advisory deadline active. |

Do not manufacture a new deadline now. The retired December8 midnight proposal is not authority. A future execution request needs a freshly researched scope-specific recommendation and explicit owner expiry/invalidation rule with enough complete operation/containment time. Package/source/PATH/environment or workload changes invalidate the narrow scope. Compose's two findings/xattr discrepancy/installation-only December12 expiry and application-image findings remain unchanged and do not transfer to this test, later builds/workloads or deployment.
