# Network & Ace Health Report

**Generated:** 2026-12-30 22:55 MST  
**Primary host:** `ace` (`192.168.5.5`)  
**NixOS:** `27.05.20261228.c4761e9` (Axolotl)  
**Kernel:** `7.3.4` running (`7.4` built — reboot required)  
**Branch / HEAD:** `main` @ `1f102be` *(working tree dirty with uncommitted changes from 2026-12-30)*  
**Uptime / load:** 48 days · load `0.62, 0.96, 1.15` (48 logical CPUs)  
**Resources:** 31 GiB RAM (10 GiB used, 20 GiB available) · 31 GiB swap (405 MiB used) · `/` 48% used (1.8 TiB free) · `/boot` 12% used · `/stor` 2% used (1.3 TiB free)

> **Note:** Point-in-time snapshot generated directly from `ace` (Prometheus, Grafana Alertmanager, systemd, Podman, DNS, TLS, and direct HTTP/ICMP probes). Replaces the retired 2026-06-26 snapshot.

---

## 1. Executive Summary

| Category | Count | Summary |
|----------|------:|---------|
| **Healthy LAN hosts** | 5 | `astracap`, `ace`, `crux`, `mars` (+ `ace-iDRAC`, `mars-iDRAC`) |
| **Critical / Down (active)** | 1 | **`elara` (`192.168.5.8`)** unreachable (ICMP, SSH, Wings, SFTP, `node_exporter`) |
| **Offline (expected)** | 3 | `nova` (disconnected), `zenith` (planned), `sally` + `sally-iDRAC` (planned) |
| **Prometheus scrape targets** | 58 / 62 up | Only `elara` (`active`) + `nova`/`zenith`/`sally` down |
| **Blackbox probes** | 42 / 50 passing | Only `elara` (`active`) + `nova`/`zenith`/`sally` failing |
| **Grafana active alerts** | 7 | 3 critical (`elara`), 4 warning (`elara` scrape, `ace`+`mars` git drift, `crux` WAN hairpin) |
| **Ace containers** | 47 running, 0 unhealthy | All 7 pods running (stale `mediawiki-upgrade` removed) |
| **Ace failed units** | 0 system / 0 user | Broken 2024 `prestonh/tmux.service` disabled & archived |
| **Monitored service versions** | 16 / 28 current | 1 patch, 4 minor, 7 major DB/cache lags |

**Overall:** Core infrastructure and all production apps on `ace` and `mars` are **healthy and serving traffic**. The only active outage is **`elara` (`192.168.5.8`)** (ARP `FAILED`, needs physical check). All software-fixable findings from the earlier 21:52 MST snapshot have been resolved (see §9); remaining items are `elara`, git commit/push on `ace` (+ `mars` drift), pending kernel `7.4` reboot, `wg-portal` sops `From:` address, and planned DB/cache upgrades.

---

## 2. Whole-Network Host Status

| Host | IP | Role / Lifecycle | Ping | Kernel | Uptime | CPU | Mem | Disk `/` | Notes |
|------|----|------------------|------|--------|--------|----:|----:|---------:|-------|
| **astracap** | `192.168.5.1` | Router (Cisco) · active | ✅ UP | — | — | — | — | — | BGP session for AbuseIPDB **Established** (10,000 prefixes) |
| **ace** | `192.168.5.5` | Central server (R730xd) · active | ✅ UP | `7.3.4` (`7.4` built) | 48.0 d | 2.3% | 35.0% | 49.8% | Reboot pending; working tree dirty |
| **crux** | `192.168.5.6` | Hydrodactyl Wings node · active | ✅ UP | `6.18.55` | 56.7 d | 2.7% | 7.7% | 41.4% | External WAN probe blind (hairpin NAT warning) |
| **mars** | `192.168.5.15` | Coolify deploy server (R410) · active | ✅ UP | `6.18.55` | 59.2 d | 4.5% | 18.0% | 12.9% | Git config drift alert active |
| **elara** | `192.168.5.8` | Hydrodactyl Wings node · **active** | ❌ **DOWN** | — | — | — | — | — | `:22`, `:443`, `:2022`, `:9100` all unreachable (3 critical alerts) |
| **nova** | `192.168.5.7` | Wings node · disconnected | ➖ DOWN | — | — | — | — | — | Expected (physically disconnected) |
| **zenith** | `192.168.5.9` | Wings node · planned | ➖ DOWN | — | — | — | — | — | Expected (not installed yet) |
| **sally** | `192.168.5.16` | PowerEdge R320 · planned | ➖ DOWN | — | — | — | — | — | Expected (not connected yet) |
| **ace-iDRAC** | `192.168.5.10` | OOB management · active | ✅ UP | — | — | — | — | — | — |
| **mars-iDRAC** | `192.168.5.11` | OOB management · active | ✅ UP | — | — | — | — | — | — |
| **sally-iDRAC** | `192.168.5.12` | OOB management · planned | ➖ DOWN | — | — | — | — | — | Expected |

---

## 3. Active Grafana Alerts (7)

| Severity | Alert | Target | Detail |
|----------|-------|--------|--------|
| **critical** | Ace service probe failed | `elara` (`192.168.5.8:22`) | SSH management unreachable |
| **critical** | Ace service probe failed | `elara` (`192.168.5.8:443`) | Wings HTTPS unreachable |
| **critical** | Ace service probe failed | `elara` (`192.168.5.8:2022`) | Wings SFTP unreachable |
| **warning** | Ace Prometheus scrape target down | `elara` (`192.168.5.8:9100`) | `node-hosts` scrape failing |
| **warning** | NixOS git config drift detected | `ace` | `/etc/nixos` has uncommitted changes (ahead/behind 0) |
| **warning** | NixOS git config drift detected | `mars` | Uncommitted changes or divergence reported by `mars` |
| **warning** | Ace external probe cannot reach the WAN path | `crux` | Expected when probing WAN IP from inside LAN without hairpin NAT |

---

## 4. Ace Services & HTTPS Probes

All vhosts probed from `ace` (loopback `/etc/hosts`):

| Service | Hostname | HTTP | Access | Notes |
|---------|----------|-----:|--------|-------|
| **Grafana** | `grafana.prestonhager.com` | `302` (`200` `/api/health`) | LAN/VPN + Keycloak | v13.4.1; restricted to LAN/VPN-only on 2026-12-30; fixed stale netavark DNAT `502` on 2026-12-30 |
| **Prometheus** | `prometheus.prestonhager.com` | `302` | LAN/VPN | v3.17.0; `58/62` targets up |
| **Keycloak** | `keycloak.prestonhager.com` | `302` | LAN/VPN (+ bridge back-channel) | Reverted to LAN/VPN-only on 2026-12-30; `/health/ready` `UP` |
| **Coolify** | `coolify.prestonhager.com` | `302` | LAN/VPN (+ `/webhooks/*`, CI `/api/*`) | v4.7.13; reverted to LAN/VPN-only; team 0 renamed to *Preston's Personal Team* |
| **Onboarding GUI** | `onboard.prestonhager.com` | `302` (`200` `/healthz`) | LAN/VPN + Keycloak `admin` | New one-step user/VPN onboarding tool (AES-256 ZIP / PGP email) |
| **Dashboard** | `dash.prestonhager.com` | `302` | LAN/VPN | Running on `:8092` |
| **Nextcloud** | `cloud.prestonhager.com` | `302` (`200` `/login`) | Public + Keycloak | v35.0.4.3; fixed nested `memegen`/`forms` `500` on 2026-12-30 |
| **Vaultwarden** | `vault.prestonhager.com` | `200` | Public (`/admin` LAN) | v1.38.0 |
| **WG Portal** | `wg.prestonhager.com` | `301` | LAN/VPN | v2.4.0; `wg0` active on UDP `:51825` |
| **WG Metrics** | `metrics.wg.prestonhager.com` | `404` | LAN/VPN | Expected on `/` (metrics path only) |
| **Technitium DNS** | `dns.prestonhager.com` | `200` | LAN/VPN (+ DoH `/dns-query`) | v15.6.2; DoH `POST` `200`, DoT `:853` valid LE cert |
| **Jellyfin** | `jellyfin.prestonhager.com` | `302` | Public | v12.4 |
| **Hydrodactyl Panel** | `panel.prestonhager.com` | `200` | Public | v6.4.2; PHP perf checks all `1` |
| **Hydrodactyl Test** | `test.panel.prestonhager.com` | `200` | LAN/VPN | v6.4.2; PHP perf checks all `1` |
| **Matrix / Synapse** | `matrix.prestonhager.com` | `302` | Public (`/_synapse/admin` LAN) | v1.167.1; `:6167/health` `OK` |
| **Server Docs** | `serverdocs.prestonhager.com` | `200` | LAN/VPN | Serving this report |
| **Homelab Homepage** | `homelab.prestonhager.com` | `200` | Public | Extensionless URLs enabled (`/guide`, `/brand`, `/privacy`, `/terms`; legacy `.html` → `301`) |
| **Homebridge** | `homebridge.prestonhager.com` | `302` | LAN/VPN | — |
| **MCP Servers** | `mcp.prestonhager.com` | `404` | LAN/VPN / bridges | Expected on `/` |
| **Service Update** | `update.prestonhager.com` | `404` | Public (GET read-only) | Expected on `/` |
| **MediaWiki** | `loftiawiki.org` / `.com` | `200` / `301` | Public | v1.47.2 LTS |

### Coolify Apps (deployed on `mars`)

| App | Hostname | Status | Notes |
|-----|----------|--------|-------|
| Animal Search (prod) | `animal-search.apps.prestonhager.com` | ✅ `200` | — |
| Animal Search (staging) | `staging.animal-search.apps.prestonhager.com` | ✅ `200` | — |
| LaTeX Collaborative Editor (prod) | `latex.prestonhager.com` | ✅ `200` | Fixed 2026-12-30: removed stale `prestonhager.github.io` record; `coolify-edge-dns` now points LAN DNS to `ace.internal.prestonhager.com` |
| LaTeX Collaborative Editor (staging) | `staging.latex.apps.prestonhager.com` | ✅ `200` | — |
| Missions | `missions.apps.prestonhager.com` | ✅ `200` | `aidenh` scoped to `Missions` (`root`) |

---

## 5. DNS & TLS

- **Technitium authoritative LAN DNS (`192.168.5.5:53`):** All `lan-dns-prober` checks passing (`grafana`, `cloud`, `dns`, `keycloak`, `ace.internal` → `192.168.5.5`).
- **DoH (`https://dns.prestonhager.com/dns-query`):** `POST` DNS wire query returns HTTP `200`.
- **DoT (`127.0.0.1:853`):** Valid Let's Encrypt cert for `CN=dns.prestonhager.com` (`Dec 2 2026` – `Mar 2 2027`).
- **Resolved findings (2026-12-30):**
  1. **`latex.prestonhager.com` (LAN zone):** Removed stale `latex = "prestonhager.github.io";` from `nixos/containers/technitium-zones.nix` (`publicSerial` `2026123002`); `coolify-edge-dns` added `latex.prestonhager.com` → `ace.internal.prestonhager.com` (`HTTP 200`).
  2. **`keycloak.prestonhager.com` (public Cloudflare DNS):** Deleted the public CNAME record (`663f32e2ec44636e857a6d8bafc2effb`) since Keycloak is LAN/VPN-only. *(Kept `coolify.prestonhager.com` for GitHub webhooks and Actions `/api/*`.)*
  3. **`grafana.prestonhager.com` (public Cloudflare DNS):** Deleted the public CNAME record (`e66f846a7717897cdf606334b156214a`) and removed Grafana from `scripts/ace-external-probe-push.sh` after restricting Grafana to LAN/VPN-only.

---

## 6. Systemd, Containers & Networking

- **Failed system units:** `0`
- **Failed user units (`prestonh`):** `0` *(disabled & archived broken 2024 `tmux.service`)*
- **Running containers:** `47`, **unhealthy:** `0`
- **Pods:** 7/7 running (`pterodactyl`, `pterodactyl-test`, `matrix-pod`, `nextcloud`, `grafana-pod`, `keycloak-pod`, `mediawiki`) — stale `mediawiki-upgrade` pod removed.
- **Netavark DNAT rules (`inet netavark`):** `32` live rules, **0 stale duplicates** (stale `10.88.1.95:3000` rules for Grafana `:8082` were removed on 2026-12-30).
- **Host health exporter (`ace_health.prom`):** `ace_health_exporter_up = 1`, `ace_health_warnings = 0`, `ace_health_critical = 0`.
- **Loki / Alloy / Suricata:**
  - `loki.service`: active (2 days uptime, serving queries; labels `filename`, `host`, `job`, `service_name`).
  - `alloy.service`: active (`promtail.service` inactive — superseded by Alloy).
  - `suricata.service`: active.

---

## 7. Security, Backups & Automation

| Check | Status | Last Run / State |
|-------|--------|------------------|
| **Local Restic backup** (`restic-backups-local`) | ✅ OK | `2026-12-30 03:44 MST` (~18 h ago) |
| **Nightly nixpkgs update** (`ace-nixpkgs-update`) | ✅ OK | `2026-12-30 04:50 MST` (`c4761e9`); will skip while `/etc/nixos` is dirty |
| **Pending reboot** (`ace_reboot_required`) | ⚠️ Pending | Running kernel `7.3.4`, built kernel `7.4` |
| **AIDE integrity check** (`aide-check.timer`) | ✅ OK | Last result `success` (`2026-12-30 11:54 MST`) |
| **ClamAV** (`podman-nextcloud-clamav`) | ✅ OK | `1.5.4/28226` (signatures `2026-12-30 06:25 UTC`) |
| **AbuseIPDB BGP blackhole** | ✅ OK | Synced `2026-12-30 19:32 MST`; **10,000** prefixes announced; BGP **Established** |
| **Coolify edge timers** (`routes`, `dns`, `nat`, `ask`) | ✅ OK | Running every minute; `result=success` |
| **Coolify Keycloak role sync** | ✅ OK | Every 5 min; preserves `team_user.access` JSON grants |
| **Monthly secret rotation** (`ace-secret-rotate`) | ✅ OK | **7 / 7 succeeded** (`technitium-pfx`, `valkey-hydrodactyl`, `valkey-nextcloud`, and `valkey-mediawiki` re-run & verified `1` on `2026-12-30`; next scheduled `2027-01-03 03:14 MST`) |

---

## 8. Service Versions (`ace_versions.prom`)

- **Current (16):** `caddy 2.11.9`, `coolify 4.7.13`, `grafana 13.4.1`, `grafana-image-renderer 5.12.15`, `hydrodactyl-panel 6.4.2`, `jellyfin 12.4`, `matrix-synapse 1.167.1`, `mediawiki 1.47.2`, `nextcloud 35.0.4`, `notify_push 1.5.1`, `nextcloud-whiteboard 2.1.3`, `prometheus 3.17.0`, `pushgateway 1.11.4`, `technitium 15.6.2`, `vaultwarden 1.38.0`, `wg-portal 2.4.0`.
- **Patch behind (1):** `nextcloud-clamav` (`1.5.4` → `1.5.5`).
- **Minor behind (4):** `nextcloud-redis` (`8.10.3` → `8.12.2`), `hydrodactyl-redis` / `hydrodactyl-test-redis` / `mediawiki-redis` (`9.1.3` → `9.2.2`).
- **Major behind (7, DB/cache engines):** `coolify-postgres` (`15.20` → `19.0`), `matrix-postgres` (`17.12` → `19.0`), `coolify-redis` (`7.4.12` → `8.12.2`), `nextcloud-mariadb` / `hydrodactyl-mariadb` (`12.3.3` → `13.1.2`), `hydrodactyl-test-mariadb` / `mediawiki-mariadb` (`11.4.13` → `13.1.2`).

---

## 9. Changes Applied on 2026-12-30

1. **Grafana `502` resolved:** Removed 8 stale `inet netavark` DNAT rules pointing port `8082` to dead IP `10.88.1.95:3000`; live `10.88.1.107:3000` rules restored access immediately.
2. **Home Manager / Nixpkgs aligned:** Updated `home-manager` input in `flake.lock` from `26.11` to `27.05` (`92be9b82`), eliminating evaluation warnings for `dylanh` and `prestonh`.
3. **Nextcloud `500` resolved:** Unnested half-extracted `custom_apps/memegen` and `custom_apps/forms` directories and ran `occ upgrade` (`memegen` → `2.1.0`, `forms` → `5.4.6`).
4. **Access hardening:** Reverted `keycloak.prestonhager.com` and `coolify.prestonhager.com` Caddy configs to LAN/tailnet/VPN-only (preserving existing back-channel/webhook/CI carve-outs).
5. **Coolify RBAC:** Renamed team `0` to *Preston's Personal Team*, removed `aidenh` from `coolify_admin`, and scoped `aidenh` to full access (`root`) on `Missions` only via `team_user.access`.
6. **Homelab site clean URLs:** Removed `.html` extensions on `homelab.prestonhager.com` with `301` redirects from legacy `.html` paths.
7. **Onboarding GUI (`onboard.prestonhager.com`):** Deployed LAN/VPN-only, Keycloak `admin`-gated one-step user provisioning tool with editable team presets, automatic `wg-portal` peer creation, encrypted email delivery (AES-256 ZIP via `7zz` or PGP via `gpg`, `From: admin@prestonhager.com`), and Hager Homelab favicon.
8. **App Launcher (`keycloak.prestonhager.com/`):** Deployed group-filtered Homelab App Launcher on `127.0.0.1:8097` (shows `/admin/` and `onboard` only to `admin` members).
9. **Coolify external domains & CNAME hint:** Enabled on-demand HTTP-01 TLS on Caddy's catch-all `"https://"` site (scoped Cloudflare DNS-01 to `ace`'s 25 own vhosts), enabled `COOLIFY_EDGE_ALLOW_EXTERNAL_DOMAINS`, and added declarative `serverCnameMap` callouts to Coolify's Add/Edit domain modals.
10. **Health report remediation:** Fixed `latex.prestonhager.com` LAN DNS, deleted public Cloudflare CNAME for `keycloak.prestonhager.com`, rotated & verified all 4 previously failed secrets (`technitium-pfx`, `valkey-hydrodactyl`, `valkey-nextcloud`, `valkey-mediawiki`), removed exited `mediawiki-upgrade` pod, disabled/archived broken 2024 `prestonh/tmux.service`, and updated `ace-nixpkgs-update.sh` to update `home-manager` alongside `nixpkgs`.
11. **Server Docs Mermaid maximize:** Added **⤢ Maximize** button with fullscreen pan/zoom viewer to all Mermaid charts.

---

## 10. Remaining Action Items

### Critical (physical / hardware)
1. **Investigate `elara` (`192.168.5.8`):** ARP entry is `FAILED` on `bond0`; check power, Ethernet cable, and Astraquasar switch port.

### High (manual / maintenance window)
2. **Commit & push `/etc/nixos` changes on `ace`** (and inspect `mars` git drift): Clears both `sec_git_drift` alerts and unblocks `ace-nixpkgs-update` nightly runs.
3. **Reboot `ace` during a maintenance window:** Activates kernel `7.4` (currently running `7.3.4`).

### Medium
4. **Fix `wg-portal` SMTP `From:` address:** Update `from: Wireguard Portal <wg@prestonhager.com>` in `nix-secrets` (`secrets/containers/wg-portal-config.yaml`) to `admin@prestonhager.com` (or add `wg@prestonhager.com` as an iCloud+ alias).

### Low
5. **Plan minor/patch bumps** for `nextcloud-clamav` (`1.5.5`) and Valkey/Redis containers (`8.12.2` / `9.2.2`), and schedule major DB upgrades (`coolify-postgres`, `matrix-postgres`, MariaDB) as needed.
