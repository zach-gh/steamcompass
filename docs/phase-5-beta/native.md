# Native private beta · offline owner runbook

PB-1–3 cover SEC-01–09, OPS-01/02 and recovery before ordinary LIB-01. This build has no live policy. The operator accepted the [four-request S-2 pass](persistent.md), permanently spent. Never run its tools or reuse its files here. D-067 permanently retires pricing. The original PR [#19](https://github.com/zach-gh/steamcompass/pull/19) and [hosted results](https://github.com/zach-gh/steamcompass/actions/runs/51700937206) cover the offline baseline only.

## What is ready

| Boundary | Disposable evidence | Owner evidence still needed |
| --- | --- | --- |
| Runtime and disk | Committed source, locked wheel RECORD checks, isolated launcher and tamper tests. Guard requires an ext4 LUKS2 mapping, private directories, memory-only swap and no configured resume device. | Review the actual package, host storage, snapshot policy, unlock, permissions and boot behavior. A filesystem type or guard alone cannot attest the host. |
| Local access | Direct TLS on IPv4 loopback. Browser bootstrap, cookie security, duplicate refusal, keyring initialization, snapshot, restart and logout. Python client verifies the private chain and rejects missing trust. Chromium uses a temporary key pin and local resolver rule. | Verify the real browser's dedicated trust, name resolution, local listener, timeout and service confinement. No proxy or plaintext backend is needed. |
| Owner synchronization | Isolated browser with synthetic transport and modeled proxy headers. Manual consent, denied requests, temporary failure, explicit recovery, local edits and revocation. Worker death after debit preserves accounting. | No actual account in this build. Verify policy binding and egress restrictions against the exact later build before authorizing PB-4. |
| Recovery | Authenticated encrypted pair, distinct secrets, partial failure, mismatched artifacts, rotation, fresh restore under hold, interrupted SQLite write, schema rollback. | Independent custody and actual retrieval, unavailable-original drill, package rollback, reboot, timing and a fresh backup on the intended installation. |

## PB-1 · Owner actions on a trusted terminal

Use a disposable **synthetic** installation first. This procedure is for a dedicated Linux desktop in the United States with systemd, cryptsetup, ext4 tools, Python matching the build, Firefox and NSS certutil. No LAN or remote administration. Do not run in a recorded shell, terminal with I/O auditing, shared screen or remote session. Keep the session free of debug logging. Do not paste secrets or token output into reports.

Review [pbctl](../../deploy/native/pbctl), [unit](../../deploy/native/steamcompass@.service), [guard](../../tools/pb_host.py), [config](../../examples/private-beta.toml) and [browser helper](../../deploy/native/open-browser). The root operation creates a locked service user, root-owned application and configuration, one new preallocated 8 GiB file under /var/lib/steamcompass-volume, a LUKS2 mapping, ext4 filesystem **inside that new mapping only**, service directories and a systemd template. It reloads the unit manager. It installs no packages, boot unlock, global trust, DNS, firewall or proxy changes. Keep at least 12 GiB free plus space for copy-on-write churn. Review snapshot and hibernation behavior. Never hibernate with the volume open. Protect the local desktop, browser, clipboard, crash reporting and any exports separately. Keep the volume passphrase offline.

Build from the reviewed checkout if an exact reviewed archive is unavailable. The destination must be new. Compare the commit, tree, launcher and archive SHA-256 with the independent build report before installing. Changed Python, dependency bytes or code require a new check.

```bash
mkdir -p -m 0700 "$PWD/local"
/usr/bin/python3 -I -S -B tools/pack_pb_native.py "$PWD/local/pb-offline"
```

Run the reviewed [installer](../../deploy/native/install-offline) from this checkout as the desktop user in an unrecorded private terminal. Set ARCHIVE to the full path to offline.tar and EXPECTED to the independently reviewed SHA-256. The installer verifies both the source and the root-owned copy. It prompts for INSTALL OFFLINE and refuses an existing destination. Stop on any failure. Never repeat init over partial state or format an existing volume.

```bash
/usr/bin/bash deploy/native/install-offline "$ARCHIVE" "$EXPECTED"
```

Record the printed **public CA fingerprint** independently. The signing key is never stored. Keep the private leaf key on the encrypted volume. Confirm the mapped device, mount, directory owners and unit definitions locally. Preserve only redacted results.

```bash
sudo cryptsetup status steamcompass
findmnt -n -o FSTYPE,OPTIONS -M /var/lib/steamcompass
sudo stat -c '%a %U %G' /var/lib/steamcompass/{data,keys,tls,snapshots}
sudo systemd-analyze verify /etc/systemd/system/steamcompass@.service
sudo /opt/steamcompass/pbctl start
sudo /opt/steamcompass/pbctl status
```

Require LUKS2 on the new file, ext4 with nosuid,nodev,noexec, four steamcompass-owned 0700 directories, two active units and exactly 127.0.0.1:8443. Check sandbox and IP-filter diagnostics locally. If the service manager cannot apply a control, stop for review. No host bind on 0.0.0.0 or IPv6. A matching port alone cannot prove identity.

## PB-2 · Sign in locally

Use the original 64-character public fingerprint as CA_SHA256. Starting the helper explicitly trusts only the local CA in a **new** RAM-backed Firefox profile. Its files can persist until logout or reboot. Close the browser and sign out when done. Do not import this CA globally, use a browser warning bypass or reuse the name for other services. Renew before the 180-day leaf expires by stopping both units, retaining the old directory, generating a new identity in an empty service-owned 0700 tls directory with the certificate command, refreshing the public CA copy and checking its new fingerprint. Use a new browser profile.

```bash
/opt/steamcompass/open-browser "$CA_SHA256"
```

Verify https://steamcompass.localhost:8443/ without any warning. In a second private local terminal define these helpers. Use these only with the encrypted mount verified. The login password is independent of any Steam credentials.

```bash
state=/var/lib/steamcompass
beta_run() {
  sudo -u steamcompass -- env -i PATH=/usr/bin LANG=C.UTF-8 \
    /usr/bin/python3 -I -S -B /opt/steamcompass/runtime/run.py "$@"
}
beta_app() { beta_run app --config /etc/steamcompass/beta.toml "$@"; }
beta_run host serve
beta_app auth bootstrap
```

Confirm DISPLAY locally. Enter the one-use token at /setup and make a unique test administrator password. Sign in, accept the local notice, use fictional data only, and visit /credentials to **initialize the keyring before making the first recoverable backup**. Leave all provider fields empty. Confirm setup is closed, logout invalidates the session and recovery via beta_app auth recover requires local interaction. Session expiry is 24 hours idle or seven days absolute. A fresh temporary profile also requires a new login.

Exercise synthetic notes, backlog, wishlist and devices. Restart the web and worker individually with `sudo systemctl restart steamcompass@serve.service` and `sudo systemctl restart steamcompass@worker.service`. Recheck the above status and edits. For shutdown run `sudo /opt/steamcompass/pbctl close` after exiting the browser. Verify the mount and mapping are gone. After an owner-controlled reboot run `sudo /opt/steamcompass/pbctl open`, then start and status as above. Manual unlock and start are deliberate. No password file or boot-time service is installed.

## PB-3 · Recover without the original

Create a fresh backup. Use the printed bundle basename for BUNDLE. Use a new non-secret batch label for LABEL each time. The worker's local retention limit is 14 snapshots. Check successful backup age daily. Same-volume snapshots cannot recover a lost drive.

```bash
beta_app backup create --destination "$state/snapshots"
beta_app backup verify --bundle "$state/snapshots/$BUNDLE"
beta_run recovery seal "$state/snapshots/$BUNDLE" "$state/keys" \
  "$state/transfer-data/$LABEL.sc" "$state/transfer-key/$LABEL.sc"
```

Use two distinct random passphrases of at least 20 characters, separately retrievable. The wrapper caps the database at 128 MiB. Reserve 1 GiB free memory and at least four times the database size on the restore volume. It seals the verified snapshot and just its matching credential key using Argon2id and AES-GCM, binding the artifacts together. A partial pair is unusable. Never overwrite a previous pair. Take another after rotation, significant edits, import or upgrade.

For example, set DATA_MEDIA and KEY_MEDIA to **different mounted independent** custody locations outside the installation. Verify both mount identities and physical independence before writing. Keep encrypted media, passphrases and recovery instructions independently available. Use only private, locally controlled storage in the declared country. Copy only ciphertext and compare digests locally.

```bash
(
  set -euo pipefail
  umask 077
  set -C
  mountpoint -q "$DATA_MEDIA"
  mountpoint -q "$KEY_MEDIA"
  [[ $(stat -c %d "$DATA_MEDIA") != $(stat -c %d "$KEY_MEDIA") ]]
  sudo -u steamcompass cat "$state/transfer-data/$LABEL.sc" > "$DATA_MEDIA/$LABEL.sc"
  sudo -u steamcompass cat "$state/transfer-key/$LABEL.sc" > "$KEY_MEDIA/$LABEL.sc"
  sudo -u steamcompass cmp "$state/transfer-data/$LABEL.sc" - < "$DATA_MEDIA/$LABEL.sc"
  sudo -u steamcompass cmp "$state/transfer-key/$LABEL.sc" - < "$KEY_MEDIA/$LABEL.sc"
  sync -f "$DATA_MEDIA" "$KEY_MEDIA"
)
```

For this synthetic drill, close the original volume and keep it unavailable. Use retrieved copies only. The separate drill-init command below creates a second **new** 8 GiB LUKS2 file under /var/lib/steamcompass-drill. It binds its own UUIDs and trust material. Like init, it requires at least 12 GiB of remaining free space. It mounts a fresh ext4 root at the original path under the same mapping name with nosuid,nodev,noexec, root:steamcompass 0750 and seven empty private subdirectories before issuing a fresh test certificate. Record its distinct public CA fingerprint as DRILL_SHA256. Verify the new device and permissions. Do not reuse either volume or its trust for the other. Never substitute personal data in this exercise.

```bash
sudo /opt/steamcompass/pbctl close
sudo /opt/steamcompass/pbctl drill-init
beta_run host prepare
sudo -u steamcompass bash -c 'umask 077; set -C; cat > "$1"' _ "$state/transfer-data/retrieved.sc" < "$DATA_MEDIA/$LABEL.sc"
sudo -u steamcompass bash -c 'umask 077; set -C; cat > "$1"' _ "$state/transfer-key/retrieved.sc" < "$KEY_MEDIA/$LABEL.sc"
beta_run recovery recover "$state/transfer-data/retrieved.sc" "$state/transfer-key/retrieved.sc" "$state/drill"
```

The only published result is drill/restored under maintenance hold. With both services stopped, promote only into verified empty scratch directories. Retain the empty directories and keep each move on the same filesystem.

```bash
(
  set -eu
  for d in data keys; do
    contents=$(sudo ls -A "$state/$d")
    test -z "$contents"
    sudo test ! -e "$state/$d.empty"
    sudo mv -T "$state/$d" "$state/$d.empty"
    sudo mv -T "$state/drill/restored/$d" "$state/$d"
  done
)
beta_app db status
beta_app maintenance status
```

Check revocations, later deletions, credential changes, spending and cooldowns against independent records. Purge anything deleted since the snapshot. If accounting cannot be reconciled, keep provider access closed. Run `beta_app maintenance review` only after reconciliation. Verify a fresh login, preserved synthetic personal edits and device settings, no automatic dispatch, a new verified backup and elapsed recovery time. Never operate two copies. Use only the drill commands on scratch. Verify the new certificate before browsing. The original trust copy remains unchanged.

```bash
sudo /opt/steamcompass/pbctl drill-start
sudo /opt/steamcompass/pbctl drill-status
/opt/steamcompass/open-browser "$DRILL_SHA256" drill
```

After the checks and fresh backup, exit Firefox and run `sudo /opt/steamcompass/pbctl drill-close`. Only then reopen the original. Keep both encrypted volumes. This proves logical recovery on one host. Physical independence of the retrieved backup and key still requires separate media.

**Interrupted writes.** Stop both units with `sudo /opt/steamcompass/pbctl stop`. Preserve the whole data directory including sidecars privately on encrypted storage. For the matching build and an interrupted DELETE journal only, run `beta_run host recover-journal`. This takes the exclusive service lock and lets SQLite perform recovery, checks schema, integrity and references, and never migrates. On refusal retain all files and use the clean restore path. Never manually delete journals.

**Update and rollback.** Stop both services, preserve and independently verify the pre-upgrade pair, original runtime, configuration, unit, TLS identity and matching Python environment. Unpack the checked candidate into a new root-owned directory. Test it on a restored synthetic copy first. Switch runtime directories by same-filesystem rename with services stopped, retaining the previous one. Recheck guard and schema. Run `beta_app db migrate` only after a verified rollback drill. Verify status, restart, data, login and backup. On failure stop, retain the failed copy, switch back and recover the matching pre-upgrade pair into clean storage. Never downgrade a database in place. A changed host interpreter requires rechecking the runtime.

**Uninstall without data loss.** Exit Firefox and close the mapping. Move only the installed template out of /etc/systemd/system into an unused root-owned archive location, then run `sudo systemctl daemon-reload`. The template is never enabled. Keep the locked system account, encrypted volume, root-owned package, config, CA fingerprint, backup pair and independent keys until recovery is proven. Erasure and account removal are separate destructive actions.

## PB-4 · Future owner decision

After all target checks pass, propose **30 days from explicit consent**, one owner, one installation, read-only GetOwnedGames/v1 with app information and played-free games excluded from the extra set, then GetRecentlyPlayedGames/v1 with count 100. Each Connect & sync queues its own check. Subsequent owner refreshes only, at most 60 total attempted calls in any rolling 24 hours, subject to any stricter allowance. Count before dispatch, honor cooldowns, never schedule or replay interrupted work automatically. No other endpoints. Revocation or expiry closes access.

This is a proposal. The reviewed policy returns no authority, steam.enabled is false, the start guard rejects activation and the unit blocks off-host traffic. A future approved change must bind the exact owner deployment and expiry, allow only the worker's required provider connection and DNS, and leave web egress blocked. Recheck those changes and the first-import checklist in [persistent.md](persistent.md). No per-refresh approval ceremony within a subsequently approved policy.
