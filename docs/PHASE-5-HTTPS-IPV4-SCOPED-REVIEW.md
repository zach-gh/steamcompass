# Native HTTPS scoped IPv4 evidence

December 9, 2026 Eastern. The owner accepted the five read-only IPv4 compatibility listings as scoped evidence following [preparation checkpoint 79438d9](PHASE-5-HTTPS-PREPARATION-RESULTS.md). Acquisition, installation and launch remain on HOLD.

## Captured results

The trusted-terminal handoff ran these five exact commands using the nft compatibility backend. All five returned zero and captured 965 bytes in total. The bounds were five seconds and 32 KiB per listing.

```text
/usr/bin/iptables-nft -w 2 -t nat -S POSTROUTING
/usr/bin/iptables-nft -w 2 -t nat -S PREROUTING
/usr/bin/iptables-nft -w 2 -t nat -S OUTPUT
/usr/bin/iptables-nft -w 2 -t mangle -S PREROUTING
/usr/bin/iptables-nft -w 2 -t mangle -S OUTPUT
```

The five listings close the specific decoding gap recorded at 79438d9. The earlier 83-command receipt remains **INCOMPLETE** with the recorded absent IPv4 default FIB. The new listings still report legacy tables present. Existing child-chain, legacy and route observations retain their original capture times. Raw captures, exact host and interface identities, and client bindings are private.

| Scope | Decoded result and effect |
| --- | --- |
| Endpoint guard | NAT PREROUTING dispatches local destinations to the Docker child. NAT OUTPUT dispatches local destinations with a loopback exclusion. The earlier child capture showed DNAT for an unrelated port. The observed rules leave the proposed early PREROUTING and post-translation INPUT drops appropriate for the scoped endpoint. |
| Client return | Mangle PREROUTING restores masked connection marks for established or related ingress when the selected mark bits are nonzero. Mangle OUTPUT saves selected nonzero marks on new local output. Bridge masquerading excludes the proposed proxy source IP. The earlier VPN postrouting capture requires a separate forwarding mark. The recorded connected-LAN route remains the expected return path with final on-LAN client bindings and unchanged routing. |
| Coverage | The assessment combines five new base-chain reads with the recorded child and routing evidence. End-to-end reachability and runner isolation remain unqualified. |

## Fixed package metadata

Upstream lists fixed source releases with PGP signatures at stable 1.30.9 and mainline 1.31.11. The public listings reviewed showed Arch extra x86_64 stable 1.30.8-1 and mainline 1.31.10-1, and CachyOS extra-v3 stable 1.30.8-1.1 and mainline 1.31.10-1.1. Each is below its respective fix boundary. A fixed signed native binary remains unverified. [Upstream releases](https://nginx.org/en/download.html) · [nginx advisories](https://nginx.org/en/security_advisories.html) · [Arch stable](https://archlinux.org/packages/extra/x86_64/nginx/) · [Arch mainline](https://archlinux.org/packages/extra/x86_64/nginx-mainline/) · [CachyOS v3 index](https://aur.cachyos.org/repo/x86_64_v3/cachyos-extra-v3/)

Both reviewed Arch listings declare glibc, libxcrypt, mailcap, OpenSSL, pcre2 and zlib. The earlier one-package projection belongs to 1.30.8-1. A fixed candidate requires exact repository and dependency metadata, a consistent transaction review, and separate authorization to verify its archive and signature. The candidate payload and matching hooks need review for snapshot, boot-lock and manager-reload effects. The retained signed 1.30.8 archive matches its recorded digest.

This documentation checkpoint preserves the prior receipts and existing HOLDs. The five reads provide scoped preparation evidence for independent review.
