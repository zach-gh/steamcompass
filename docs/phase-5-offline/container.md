# Future application image dependencies

Reviewed December 23, 2026 for SEC-07. [Hosted run 51438455938](https://github.com/zach-gh/steamcompass/actions/runs/51438455938) could no longer resolve the two shadow packages at `1:4.17.4-2+deb13u1`. Debian’s signed trixie-security amd64 index now lists only the replacement for both. The [Dockerfile](../../Dockerfile) keeps the reviewed Python 3.14.10 slim-trixie amd64 digest in both stages. These changes apply only to new builds. The [retained Mojito images, evidence, rollback materials and approval boundaries](../PHASE-5-RELEASE-READINESS.md#exact-lan-artifact-disposition) are unchanged.

| Runtime packages | Exact pin | Review |
| --- | --- | --- |
| `login.defs`, `passwd` | `1:4.17.5-0+deb13u1` | [DSA-6714-1](https://security-tracker.debian.org/tracker/DSA-6714-1) addresses account utility argument handling and retains the [earlier mapping helper fix](https://security-tracker.debian.org/tracker/CVE-2026-135901). The two packages share a source. The app still runs as UID/GID 10001 and the build strips privilege bits after installation. |
| `libc6`, `libc-bin` | `2.41-12+deb13u6` | The [recorded base layer](../phase-5-focused-evidence/current-image-raw.json) has both at `2.41-12+deb13u5`. The pair brings the [Debian security update](https://security-tracker.debian.org/tracker/CVE-2026-136270) into the build recipe. It stays on glibc 2.41, satisfies the new passwd dependency of at least 2.38 and uses the existing libgcc-s1. |
| `libssl3t64`, `openssl`, `openssl-provider-legacy` | `3.5.10-1~deb13u1` | [OpenSSL pins retained](https://security-tracker.debian.org/tracker/source-package/openssl). |
| `libzstd1` | `1.5.7+dfsg-1+deb13u1` | [Zstandard pin retained](https://security-tracker.debian.org/tracker/source-package/libzstd). |

Both [Debian security archive signatures](https://ftp-master.debian.org/keys.html) verified on the [December 23 17:04 UTC InRelease](https://deb.debian.org/debian-security/dists/trixie-security/InRelease) using temporary public keys for Debian 12 and 13. The [amd64 index](https://deb.debian.org/debian-security/dists/trixie-security/main/binary-amd64/by-hash/SHA256/0cdbbf159a870b92413bc6e1e20f228c9b68748de65c9124ae22b29506b7f58a) matched its signed size of 322,312 bytes and SHA-256. All eight pins matched. The four changed package files matched their index sizes and SHA-256 values. Static inspection covered control metadata and dependencies. No package was installed locally. Future images require their own security review, including remaining Debian findings.

## Handling package rotation

[APT](https://manpages.debian.org/trixie/apt/apt-get.8.en.html) fails the build on index errors, requests exact upgrades of installed packages and refuses removals. The build verifies the installed state and version of every pin with [dpkg-query](https://manpages.debian.org/trixie/dpkg/dpkg-query.1.en.html). This preserves explicit dependency selection while availability still depends on current mirrors.

Before a release build, compare the pins against fresh signed indexes. Review superseded versions as a group by source package, check advisories and dependencies, then rebuild and audit the resulting image. A reviewed cache of the exact files and signed metadata would improve long-term reproducibility. [Debian snapshots](https://snapshot.debian.org/) also retain historical packages, but older security indexes expire and can miss later fixes. Keep signature and freshness checks enabled. No automatic fallback to unpinned versions or expired indexes is configured.
