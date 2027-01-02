# `/etc/nixos` & Ace Review (2027-01-01)

A combined configuration review of `/etc/nixos` (flake, host modules, shared NixOS modules, security, automation, and uncommitted working-tree changes) and live audit of **`ace` (`192.168.5.5`)** captured on **2027-01-01 19:47 MST**.

> This repo is public. Operational findings, config defects, and version gaps are documented here; exploit details and secret values are intentionally omitted.
>
> For the rest of the homelab fleet (`crux`, `mars`, `elara`, network gear, OOB, planned hosts, and workstations), see [Network & Fleet Review (2027-01-01)](../shared/network-review-2027-01-01.md).

---

## Executive Summary

| Area | State | Summary |
|---|---|---|
| **Live host** | Operational | `ace` up 49d 22h, load `1.38 / 1.05 / 0.95` (48 CPUs), 21 GiB / 31 GiB RAM free, `/` 48% (`1.8T` free), `/stor` 2% (`1.3T` free) |
| **OS / Kernel** | Reboot pending | Running NixOS `27.05.20261228.c4761e9` (Axolotl) on **kernel `7.3.4`**; **kernel `7.4`** is built (`ace_reboot_required = 1`) |
| **Systemd failed units** | **2 failed** | `ace-nixpkgs-update.service` (dirty `/etc/nixos`) and `aide-check.service` (`/root/.gemini` + 3 modified `/etc/nixos` files) |
| **Containers & pods** | Healthy | 47 containers running, 7/7 pods `Running`, 0 unhealthy |
| **Flake evaluation** | **7 / 8 pass** | All 7 deployable targets pass (`ace`, `mars`, `crux`, `nova`, `elara`, `ph-nixos`, `ph-nixos-wsl`); `zenith` fails as expected (no hardware config) |
| **Git working tree** | **Dirty (blocker)** | 54 unstaged modified/new files (`+6,786 / −290`), 1 staged file, untracked `__pycache__/` dirs, and **28 git stashes** |
| **Backups** | Local OK / No off-site | `restic-backups-local` succeeded `2027-01-01 03:41 MST`; still same-chassis (`/stor` on `sda1`) |
| **DNS / PHP / Store / Secrets** | Healthy | LAN DNS prober 7/7, PHP perf 14/14, `nix-store --verify` OK, secret rotation 8/8 (`1`), AbuseIPDB BGP Established (`10,000` prefixes) |
| **Service versions** | 16 / 28 current | 1 patch behind, 4 minor behind, 7 major behind (4 MariaDB also have in-series patches) |

---

## 1. Host Snapshot (`ace` — `192.168.5.5`)

| Field | Live value |
|---|---|
| Hardware | Dell PowerEdge R730xd |
| Bonding (`bond0`) | IEEE 802.3ad LACP: **`eno1`** (up) + **`eno3`** (up) |
| Booted system | `nixos-system-ace-26.11.20261111.d4f25a3` (kernel `7.3.4`) |
| Current system | `nixos-system-ace-27.05.20261228.c4761e9` (kernel **`7.4`** — reboot pending) |
| Uptime / load | `49d 22h 26m` · `1.38, 1.05, 0.95` |
| Memory / swap | `10 GiB` used / `31 GiB` (`21 GiB` available) · `1.0 GiB` swap used / `31 GiB` |
| Filesystems | `/` (`sdb2`) `1.7T / 3.6T` (48%) · `/boot` (`sdb1`) `63M / 1.1G` (6%) · `/stor` (`sda1`) `21G / 1.4T` (2%) |
| Tailscale | `100.117.136.82` (`ace`, offers exit node); peers `desktop` (offline 69d), `ph-01` (offline 30d) |
| Suricata logs | Daily rotation active (`eve.json` ~651 MB today + 7 rotated archives `eve.json.1`–`.7.gz`) |
| Cisco syslog | Active at `/var/log/cisco-syslog/cisco.log` (captured WAN flaps & BGP prefix warnings; see [network review](../shared/network-review-2027-01-01.md#astracap-19216851--cisco-2911-router)) |

### Pods & Containers (47 running)

- **Pods (7/7 `Running`):** `pterodactyl` (4), `pterodactyl-test` (4), `matrix-pod` (3), `nextcloud` (7), `grafana-pod` (3), `keycloak-pod` (3), `mediawiki` (4).
- **Standalone / CI containers:** `coolify`, `coolify-db`, `coolify-redis`, `dashboard`, `jellyfin` (healthy), `prometheus`, `pushgateway`, `technitium`, `vaultwarden`, `wg-portal`, `wings-test-docker`, plus 8 self-hosted GitHub Actions runners (`github-runner-ace-1..4`, `github-runner-ace-ep-1..4`).

---

## 2. Live Findings on `ace`

### High Priority

1. **`ace-nixpkgs-update.service` failing nightly (2 nights in a row).**
   - Failed on both `2026-12-31 04:40 MST` and `2027-01-01 04:39 MST` with:
     `skipping: /etc/nixos has uncommitted changes` (`ace_nixpkgs_update_success = 0`).
   - Caused by the large uncommitted 2026-12-30 change set sitting in `/etc/nixos` (see §3).
   - **Action:** Review, clean up untracked `__pycache__/` files, split/commit, and push `/etc/nixos` to `origin/main` to unblock nightly updates and clear `homelab_git_drift{host="ace"} = 1`.

2. **`aide-check.service` failing (`2027-01-01 12:31 MST`).**
   - Summary: `58` added, `2` removed, `24` changed.
   - Changed entries consist of:
     - 3 uncommitted `/etc/nixos` files (`docs/homebridge-ace.md`, `hosts/ace/default.nix`, `nixos/homebridge/default.nix`)
     - Live Antigravity runtime/session/log files under `/root/.gemini/` and `/root/.antigravity-hub-server/`
   - **Action:** Add exclusions for `!/root/\.gemini` and `!/root/\.antigravity-hub-server` in `nixos/security/aide.nix` (matching the existing `!/root/\.claude` exclusions) so normal tool sessions do not mask real integrity drift.

3. **Kernel `7.4` reboot pending.**
   - `ace` has been up 49+ days on kernel `7.3.4` (`26.11.20261111.d4f25a3`), while the current system generation (`27.05.20261228.c4761e9`) builds kernel `7.4`.
   - **Action:** Schedule a brief maintenance-window reboot.

4. **No off-site backups (carried over from Oct 2026 audit).**
   - `restic-backups-local.service` succeeded at `2027-01-01 03:41:30 MST`, writing to `/stor/backup/restic` on `sda1`. That protects against `sdb` failure or bad upgrades, not chassis loss, fire, or theft.

### Medium / Low Priority

5. **False-positive critical disk-I/O findings in `ace_health.prom`.**
   - `ace_health.prom` reported `ace_health_critical = 3`:
     - `sdb ~100% busy — storage bottleneck`
     - `sdb2 ~100% busy — storage bottleneck`
     - `Failed units: ● ● `
   - Live `vmstat 1 2` showed **0% iowait** (`bi=36 bo=64` on sample 2).
   - **Root cause (2 bugs in `/home/prestonh/server-health.sh`):**
     - Lines 234 & 243 sum read time + write time (`drt + dwt`) from `/proc/diskstats` fields 8 and 13 instead of field 10 (`io_ticks`), double-counting concurrent read/write I/O.
     - Line 399 runs `systemctl --failed --no-legend --no-pager | awk '{print $1}'`, which grabs systemd's leading bullet `●` instead of the unit names. Use `systemctl list-units --state=failed --plain --no-legend`.

6. **28 git stashes accumulated in `/etc/nixos`.**
   - Up from 27 in Oct 2026 (many old WIP stashes on retired `dell-poweredge-r730xd` branch). Review and drop obsolete entries.

7. **Still-open config flags on `ace`.**
   - `hosts/ace/default.nix:139`: `homelab.security.cisco.backup.enable = false;` (automated Cisco running-config backup still disabled pending `secrets/cisco.yaml`).
   - `hosts/ace/default.nix:220`: `homelab.homebridge.tuya.secretConfigured = false;`
   - `nixos/backup.nix:78–87`: `nextcloud-db` password mismatch workaround (extracting credentials from `config.php` at dump time) is still active.

---

## 3. `/etc/nixos` Repository & Code Review

### Working Tree State (`main @ 1f102be`)

- **Unstaged:** 54 modified/new files (`+6,786 / −290` lines), dominated by:
  - New apps: `apps/onboard/` (~4,700 lines across 5 files) and `apps/launcher/server.py` (596 lines), plus `nixos/services/onboard.nix`, `nixos/services/launcher.nix`, and `nixos/caddy/onboard.nix`.
  - New shared module: `nixos/pterodactyl-node.nix` (263 lines).
  - Caddy / SSO / Coolify updates: `acme-dns.nix`, `grafana.nix`, `keycloak.nix`, `coolify-edge.nix`, `coolify-sso.nix`, `edge-sync.py`, CNAME hint templates, `keycloak-realm.nix`, `technitium-zones.nix`.
  - Homepage clean-URL changes (`apps/homepage/*.html`, `sitemap.xml`).
  - Docs updates (`docs/ace-health-report.md`, `docs/add-new-server.md`, `docs/homebridge-ace.md`, Mermaid fullscreen viewer).
- **Staged (not committed):** `nixos/homebridge/plugins/hubspace-platform.nix` (32 lines).
- **Untracked artifacts:** `apps/launcher/__pycache__/*.pyc` and `apps/onboard/__pycache__/*.pyc` — add `__pycache__/` and `*.pyc` to `.gitignore` and remove them from `/etc/nixos`.

### Flake Evaluation Across All Targets (`2027-01-01`)

| Target | Evaluation | Notes |
|---|---|---|
| `ace` | ✅ Pass | `nixos-system-ace-27.05.20261228.c4761e9.drv` |
| `mars` | ✅ Pass | `nixos-system-mars-27.05.20261228.c4761e9.drv` |
| `crux` | ✅ Pass | `nixos-system-crux-27.05.20261228.c4761e9.drv` |
| `nova` | ✅ Pass | `nixos-system-nova-27.05.20261228.c4761e9.drv` |
| `elara` | ✅ Pass | `nixos-system-elara-27.05.20261228.c4761e9.drv` |
| `ph-nixos-wsl` | ✅ Pass | `nixos-system-ph-nixos-wsl-27.05.20261228.c4761e9.drv` |
| **`ph-nixos`** | ✅ Pass *(fixed 2027-01-01)* | Disabled `services.gnome.gcr-ssh-agent.enable` in `nixos/yubikey.nix` |
| `zenith` | ❌ Fail *(expected)* | Missing `nixpkgs.hostPlatform` (no hardware config yet) |

### Static Configuration & Docs Defects Found

| Location | Severity | Finding | Recommended fix |
|---|---|---|---|
| `nixos/yubikey.nix` + `nixos/gnome/` | **High** | **`ph-nixos` fails `nix eval`:** `services.yubikey-agent.enable` conflicts with GNOME's `services.gnome.gcr-ssh-agent.enable` on nixpkgs `c4761e9` (`only one SSH agent can be installed at a time`). | Disable `services.gnome.gcr-ssh-agent.enable` in `nixos/gnome/` or `hosts/ph-nixos/`, or disable `yubikey-agent`. |
| `nixos/security/aide.nix` | Medium | Excludes `/root/.claude*` but **not** `/root/.gemini` or `/root/.antigravity-hub-server`, causing daily `aide-check` failures on `ace`. | Add `!/root/\.gemini` and `!/root/\.antigravity-hub-server`. |
| `nixos/default.nix:48–51` | Low | `boot.kernelParams` has `"vm.overcommit_memory=1"` and `"vm.overcommit_ratio=150"` without the `sysctl.` prefix, so the kernel ignores them. `hosts/ace/default.nix:64` overrides `vm.overcommit_memory`, leaving `vm.overcommit_ratio` unset everywhere and `vm.overcommit_memory` unset on other hosts. | Move both to `boot.kernel.sysctl` (or remove if only wanted on `ace`). |
| `nixos/default.nix:62` | Low | `networking.networkmanager.enable = true` is set globally, including on static-IP headless servers (`ace`, `mars`, `crux`, `elara`), forcing `hosts/ace/default.nix:129` to disable `NetworkManager-wait-online`. | Move NetworkManager to desktop/laptop profile (`nixos/gnome/`) or disable it in `nixos/headless/` and server hosts. |
| `hosts/ace/default.nix:36` | Info | Misleading comment `# hardware configuration for the MSI Summit E16 Flip` sits above `dell-poweredge-730xd/hardware-configuration.nix`. | Update comment to PowerEdge R730xd. |
| `docs/site/src/ace/index.md:11` | Info | Listed `bond0` as `eno1 + eno2`; live `/proc/net/bonding/bond0` and `hosts/ace/default.nix:98` both use **`eno1 + eno3`**. | Fixed in this review. |
| `/home/prestonh/server-health.sh:234,243,399` | Low | Disk util sums read+write time (double-counting concurrent I/O) and failed-unit parser captures `●` instead of unit names. | Use field 10 (`io_ticks`) and `systemctl list-units --state=failed --plain --no-legend`. |
| `hosts/ace/default.nix:191–212` | Info | Eight GitHub runner containers capped at `4 GiB` each (`32 GiB` peak vs `31 GiB` physical RAM); relies on swap during simultaneous heavy CI. | Already documented; monitor swap/OOM if concurrent jobs spike. |
| `nixos/backup.nix:82` | Info | `ncenv=$(mktemp /run/nc-dump.XXXXXX)` works, though wrapping cleanup in a `trap` ensures removal even on interrupted runs. | Minor hardening. |
| `nixos/security/git-drift.nix` | Info | Note: `mars` is still running an older Oct 23 generation where `branch` defaulted to `dell-poweredge-r730xd`, causing false-positive drift alerts (see [network review](../shared/network-review-2027-01-01.md#mars-192168515--dell-poweredge-r410-coolify-deploy-server)). | Redeploy `mars` from `main`. |

### Strengths Worth Noting

- `hosts/ace/default.nix:120–126` properly sets `restartIfChanged = false` on `bond0-netdev`, address units, and `network-setup` to prevent the Oct 24 switch outage from recurring.
- `nixos/monitoring/scripts/ace-nixpkgs-update.sh` builds before switching, rolls back on unit failure or lost default route/internet, validates Caddy plugin hash bumps with a second independent fetch, and updates `home-manager` alongside `nixpkgs`.
- `nixos/backup.nix` avoids passing database passwords via container CLI argv (using `MYSQL_PWD` / root-only env file), writes atomically via temp files, and uses SQLite online `.backup`.
- `nixos/security/` keeps strong defaults: declarative SSH keys on nodes, forwarding restricted, Suricata ET Open rotating daily, `nix-store --verify` passing, and AbuseIPDB BGP blackholing active.

---

## 4. Monitored Service Versions (`ace_versions.prom`)

**16 / 28** tracked services are on the latest upstream version:

- **Current (16):** `caddy 2.11.9`, `coolify 4.7.13`, `grafana 13.4.1`, `grafana-image-renderer 5.12.15`, `hydrodactyl-panel 6.4.2`, `jellyfin 12.4`, `matrix-synapse 1.167.1`, `mediawiki 1.47.2`, `nextcloud 35.0.4`, `nextcloud-whiteboard 2.1.3`, `notify_push 1.5.1`, `prometheus 3.17.0`, `pushgateway 1.11.4`, `technitium 15.6.2`, `vaultwarden 1.38.0`, `wg-portal 2.4.0`.
- **Patch behind (1):** `nextcloud-clamav` (`1.5.4` → `1.5.5`).
- **Minor behind (4):** `nextcloud-redis` (`8.10.3` → `8.12.2`), `hydrodactyl-redis` (`9.1.3` → `9.2.2`), `hydrodactyl-test-redis` (`9.1.3` → `9.2.2`), `mediawiki-redis` (`9.1.3` → `9.2.2`).
- **Major behind (7, DB/cache engines):**
  - `nextcloud-mariadb` (`12.3.3` → `13.1.2`; in-series patch **`12.3.4`** available)
  - `hydrodactyl-mariadb` (`12.3.3` → `13.1.2`; in-series patch **`12.3.4`** available)
  - `hydrodactyl-test-mariadb` (`11.4.13` → `13.1.2`; in-series patch **`11.4.14`** available)
  - `mediawiki-mariadb` (`11.4.13` → `13.1.2`; in-series patch **`11.4.14`** available)
  - `matrix-postgres` (`17.12` → `19.0`)
  - `coolify-postgres` (`15.20` → `19.0`)
  - `coolify-redis` (`7.4.12` → `8.12.2`)

---

## 5. Prioritized Action Plan for `ace` & `/etc/nixos`

1. **Done (2027-01-01):**
   - Fixed `ph-nixos` SSH agent conflict (`nixos/yubikey.nix`).
   - Excluded `/root/.gemini` and `/root/.antigravity-hub-server` in `nixos/security/aide.nix`.
   - Moved `vm.overcommit_memory` and `vm.overcommit_ratio` to `boot.kernel.sysctl` in `nixos/default.nix`; made `networking.networkmanager.enable` `lib.mkDefault true`.
   - Fixed `hosts/ace/default.nix:36` hardware comment and `docs/site/src/ace/index.md` `bond0` interface list (`eno1 + eno3`).
   - Fixed `/home/prestonh/server-health.sh` (`io_ticks` disk utilization + `systemctl list-units --state=failed --plain`).
   - Added `__pycache__/` and `*.py[cod]` to `.gitignore` and deleted stale bytecode caches.
   - Marked `elara` as `disconnected` / disabled in monitoring, NFS, and Caddy.
   - Bumped `nextcloud-clamav` (`1.5.4 → 1.5.5`), `nextcloud-redis` (`8.10.3 → 8.12.2`), and `nextcloud-mariadb` / `hydrodactyl-mariadb` (`12.3.3 → 12.3.4`).
2. **Reboot `ace` in a maintenance window** — activates kernel `7.4`.
3. **Review and prune the 28 git stashes** (kept untouched pending manual confirmation).
4. **Plan off-site encrypted restic backups** (plus `nextcloud-db` password mismatch, `cisco.backup.enable`, `homebridge.tuya.secretConfigured`, and major DB/cache upgrades).
