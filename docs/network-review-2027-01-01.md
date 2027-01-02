# Network & Fleet Review (2027-01-01)

Live audit and configuration review of every system on the homelab network **other than `ace`**, captured on **2027-01-01 19:47 MST** from `ace` (ICMP, SSH to `crux` and `mars`, Prometheus/textfile metrics, `cisco.log`, Tailscale, and `/etc/nixos` flake inspection).

> For `ace` and the `/etc/nixos` repository review, see [`/etc/nixos` & Ace Review (2027-01-01)](../ace/review-2027-01-01.md).
> This repository is public; exploit details and credentials are intentionally omitted.

---

## Fleet Summary Matrix

| System | IP / Address | Role / Lifecycle | Reachability | OS / Kernel | Reboot pending | Failed units | Git / Config state | Priority finding |
|---|---|---|---|---|---|---|---|---|
| **[`crux`](../pterodactyl-nodes/crux.md)** | `192.168.5.6` | Wings node · active | ✅ UP (ICMP + SSH) | NixOS `26.11.20261124.58d0d3e` · `6.18.55` | **`6.18.65` built** | `0` | Clean, **24 behind `origin/main`** | Update + reboot; hairpin NAT probe warning |
| **[`mars`](../poweredge/mars.md)** | `192.168.5.15` | Coolify server (R410) · active | ✅ UP (ICMP + SSH) | NixOS `26.11.20261023.3ec6363` · `6.18.55` | **`6.18.58` built** | **`1` (`aide-check`)** | Clean on `main` @ `e1c8509` (old unit checks retired branch!) | Redeploy from `main`, reboot, fix AIDE baseline |
| **[`elara`](../pterodactyl-nodes/elara.md)** | `192.168.5.8` | Wings node · **disconnected** | ➖ DOWN (expected) | — | — | — | Marked `disconnected` in Nix config | Physically off network; may partition a new machine later |
| **[`astracap`](./network-astracap.md)** | `192.168.5.1` | Cisco 2911 router · active | ✅ UP (ICMP + syslog) | IOS 15.7 | — | — | BGP Established (`10,000` prefixes) | `%BGP-4-MAXPFX` warning every 6h; 2 WAN flaps Dec 31 |
| **[`astraquasar`](./network-astraquasar.md)** | `192.168.5.3` | Cisco switch · active | ✅ UP (ICMP) | IOS-XE | — | — | Web UI disabled (Oct 2026) | IOS-XE upgrade & VLAN segmentation still open |
| **`ace-iDRAC`** | `192.168.5.10` | OOB (R730xd) · active | ✅ UP (ICMP + HTTPS 302) | — | — | — | HSTS + `SAMEORIGIN` | Hardening/firmware audit items open |
| **[`mars-iDRAC`](../poweredge/mars-idrac.md)** | `192.168.5.11` | OOB (R410 iDRAC 6) · active | ✅ UP (ICMP) | — | — | — | Legacy TLS (no modern curl reply) | EOL iDRAC6; restrict port when unused |
| *(unknown wireless)* | `192.168.5.4` | Unidentified client | ✅ UP (ICMP) | — | — | — | MAC `94:83:c4:42:34:03` (`STALE`) | Occupying reserved `.1`–`.20` static range |
| *(legacy DNS)* | `192.168.5.2` | Old router `ip name-server` | ➖ DOWN | — | — | — | Unused | Remove leftover from router config |
| **[`nova`](../pterodactyl-nodes/nova.md)** | `192.168.5.7` | Wings node · disconnected | ➖ DOWN (expected) | — | — | — | Flake template kept | Physically disconnected |
| **[`zenith`](../pterodactyl-nodes/zenith.md)** | `192.168.5.9` | Wings node · planned | ➖ DOWN (expected) | — | — | — | Missing `hardware.nix`; still DHCP | Add hardware/disko config before install |
| **[`sally`](../poweredge/sally.md)** | `192.168.5.16` | PowerEdge R320 · planned | ➖ DOWN (expected) | — | — | — | Not in flake yet | Not connected |
| **[`sally-iDRAC`](../poweredge/sally-idrac.md)** | `192.168.5.12` | OOB (R320) · planned | ➖ DOWN (expected) | — | — | — | Not connected | Not connected |
| **[`ph-nixos`](../ph-nixos/index.md)** | DHCP / client | GNOME laptop | Client | — | — | — | Reviewed from flake | Client workstation; no homelab services |
| **`ph-nixos-wsl`** | WSL2 / client | NixOS-WSL dev env | Client | — | — | — | Reviewed from flake | `prestonh` UID pinned `1001` (legacy install) |
| **Tailscale peers** | `100.90.147.103` (`desktop`), `100.76.103.79` (`ph-01`) | Windows clients | ➖ Offline | — | — | — | `desktop`: 69d · `ph-01`: 30d | Informational |

---

## Active Servers (Live SSH Reviews)

### `crux` (`192.168.5.6`) — Dell OptiPlex 7050 (Wings Node)

- **State:** Healthy, **0 failed systemd units**.
- **Uptime / resources:** Up `58d 14h`, load `0.27, 0.10, 0.10`, RAM `1.2 GiB / 15 GiB` (`14 GiB` available), swap `821 MiB / 8.8 GiB`, `/` (`nvme0n1p2`) `82G / 225G` (**39%**), `/boot` `168M / 511M` (33%), NFS `/mnt/pterodactyl-share` mounted from `ace` (2%).
- **OS & kernel:** Booted `nixos-system-crux-26.11.20261003.a7868a7` (**kernel `6.18.55`**); current `nixos-system-crux-26.11.20261124.58d0d3e` (**kernel `6.18.65` built — reboot pending**).
- **Services & containers:**
  - `wings`, `docker`, `mysql` (MariaDB), `prometheus`, `node_exporter`, `blackbox_exporter`, `alloy` all active.
  - 3 Docker game-server containers running (`Up 8 weeks`).
  - Listening ports: `:22` (SSH), `:111` (rpcbind), `:443` (Wings), `:2022` (Wings SFTP), `:3306` (MariaDB, loopback), `:9090` (Prometheus), `:9100` (`node_exporter`), `:9115` (`blackbox_exporter`), `:12345` (Alloy, loopback), plus 3 container ports on `192.168.5.6` (`34197`, `59829`, `59830`).
- **Security & automation:**
  - `aide-check.service`: **SUCCESS** (last run `2026-12-31 21:31 MST`).
  - `homelab-nix-store-verify.service`: **SUCCESS** (`homelab_nix_store_verify_failed = 0`, last run `2026-12-27`).
  - `ace-external-probe-push.timer`: running every 5 min (still blind to WAN IP due to missing hairpin NAT on `astracap`).
- **Findings:**
  1. **24 commits behind `origin/main`:** `/etc/nixos` is clean at `e1c8509` (PR #37). Pull `main` and rebuild `crux` (after `ace`'s working tree is committed/pushed).
  2. **Reboot pending:** Kernel `6.18.65` is built vs running `6.18.55` (58 days uptime).
  3. **Log noise (benign):** `wings` logs recurring `TLS handshake error ... EOF` on `:443` and `sftp: failed to accept inbound connection error=EOF` on `:2022` from `192.168.5.5` — these are Prometheus blackbox TCP health probes closing immediately after connect.

### `mars` (`192.168.5.15`) — Dell PowerEdge R410 (Coolify Deploy Server)

- **State:** Operational workloads, **1 failed systemd unit (`aide-check.service`)** and a **stale false-positive git-drift alert**.
- **Uptime / resources:** Up `61d 2h`, load `0.19, 0.40, 0.48`, RAM `4.4 GiB / 23 GiB` (`19 GiB` available), swap `87 MiB / 8.0 GiB`, `/` (`sda3`) `33G / 450G` (**8%**, `394G` free).
- **OS & kernel:** Booted `nixos-system-mars-26.11.20261003.a7868a7` (**kernel `6.18.55`**); current `nixos-system-mars-26.11.20261023.3ec6363` (**kernel `6.18.58` built — reboot pending**).
- **Services & containers:**
  - `docker`, `sshd`, `prometheus-node-exporter`, `alloy` active.
  - **19 Docker containers running, 0 unhealthy/exited:** `coolify-proxy` (`traefik:v3.7`), `coolify-proxy-error-pages`, `coolify-sentinel` (`1.1.10`), 2× `mariadb:11.4`, 5× `chrislusf/seaweedfs:4.41`, `pocketid/pocket-id:v2`, and app containers (`wiputkhu...`, `til4tnx...`, `v50rlef...`, `0izehps...` web/api/mysql, `p3qdkav...`, `6qempts...`).
  - Listening ports: `:22` (SSH), `:80` (`coolify-proxy`), `:9100` (`node_exporter`), `:12345` (Alloy, loopback).
- **Security & automation:**
  - `homelab-nix-store-verify.service`: **SUCCESS** (`homelab_nix_store_verify_failed = 0`, last run `2026-12-27`).
  - `docker-prune.timer` and `nix-gc.timer` scheduled normally.
- **Findings:**
  1. **Stale generation causing false-positive git drift alert (Medium):**
     - `mars` actually has a **clean** `/etc/nixos` checkout on `main @ e1c8509` (same commit as `crux`, hasn't fetched newer `origin/main`).
     - However, its deployed `homelab-git-drift` script from the Oct 23 generation (`26.11.20261023.3ec6363`) is **still checking against the retired `origin/dell-poweredge-r730xd` branch**, so it emits:
       `homelab_git_drift{host="mars"} 1`, `homelab_git_unpushed 1`, `homelab_git_ahead 3`.
     - **Fix:** Redeploy `mars` from `main` (which sets `gitDrift.branch = "main"`).
  2. **`aide-check.service` failing (Medium):**
     - Failed at `2027-01-01 09:10 MST` with **601 added entries** (all `/etc/nixos/*` files added since the Nov 4 AIDE baseline!) and 1 changed entry (`Directory: /etc/nixos`).
     - **Fix:** Redeploying/re-activating `mars` from `main` runs `homelabAideInit` and re-baselines AIDE cleanly.
  3. **Outdated OS & reboot pending (Medium):** `mars` is running an Oct 23 generation (even older than `crux`'s Nov 24 build) with kernel `6.18.58` waiting on a reboot after 61 days uptime.

### `elara` (`192.168.5.8`) — Dell OptiPlex (Wings Node)

- **State:** **Physically disconnected (expected).**
- Off the network as of 2027-01-01; may be replaced/repartitioned with a new machine later.
- **Fixed in `/etc/nixos`:** Marked `lifecycle = "disconnected"` in `nixos/monitoring/lan-servers.nix`, removed from `activeNodes` in `nixos/nfs/default.nix`, and set `enable = false` in `nixos/caddy/lib.nix` so it stops generating false critical alerts, NFS exports, and Caddy certs while offline.

---

## Network Edge, OOB & Unidentified Devices

### `astracap` (`192.168.5.1`) — Cisco 2911 Router

- **State:** Ping UP; AbuseIPDB BGP peering **Established** (`homelab_abuseipdb_bgp_established = 1`, **`10,000`** prefixes announced by `ace`).
- **New live findings from `/var/log/cisco-syslog/cisco.log`:**
  1. **`%BGP-4-MAXPFX` warning firing every ~6 hours:**
     ```text
     %BGP-4-MAXPFX: Number of prefixes received from 192.168.5.5 (afi 0) reaches 9001, max 12000
     ```
     Seen at `Dec 31 19:33`, `Jan 1 01:29`, `07:17`, `13:21`, and `19:17 MST`. Because `ace` announces `10,000` AbuseIPDB prefixes, it continuously sits above Cisco's 75% warning threshold (`9,000 / 12,000`).
     **Fix:** Raise `neighbor 192.168.5.5 maximum-prefix` above ~`15000` (e.g., `20000 80 warning-only`) or lower `maxPrefixes` on `ace` below `9000`.
  2. **Two brief WAN (`GigabitEthernet0/0`) flaps on 2026-12-31:**
     - `16:58:30` → `16:58:44 MST` (~14s down), DHCP reassigned `10.0.0.145`.
     - `16:59:11` → `16:59:22 MST` (~11s down), DHCP reassigned `10.0.0.145`.
     - Worth watching for ISP modem instability.
- **Open items from Oct 2026 audit:** Disable WAN-facing router services (DNS, CDP, proxy-ARP, redirects), add inbound WAN ACL + uRPF, remove stale `ip name-server 192.168.5.2`, plan edge router replacement (Cisco 2911 / IOS 15.7 past end of support), and enable `homelab.security.cisco.backup.enable` on `ace`.

### `astraquasar` (`192.168.5.3`) — Cisco Switch

- **State:** Ping UP (SSH credentials not queried in this read-only check).
- **Open items from Oct 2026 audit:** Plan IOS-XE upgrade to `16.12.10a+`, replace remaining type-7 VTY passwords (with `aaa new-model`), require SSH keys, add NTP + syslog to `ace`, label ports for `elara` and `mars`, and plan VLAN segmentation (management, servers, game nodes, LAN/Wi-Fi, IoT).

### Out-of-Band Management (iDRACs)

- **`ace-iDRAC` (`192.168.5.10`):** Ping UP; HTTPS responds `302 Moved Temporarily` with `Strict-Transport-Security: max-age=63072000` and `X-Frame-Options: SAMEORIGIN`. Open audit items: disable IPMI-over-LAN/VNC/unused SNMP, verify firmware & TLS min version, rotate root password.
- **`mars-iDRAC` (`192.168.5.11`):** Ping UP; modern `curl -I` got no HTTP response (expected for EOL iDRAC6 legacy TLS). Open audit item: keep switch port `Gi2/0/48` shut when not actively needed, or isolate on a management VLAN.
- **`sally-iDRAC` (`192.168.5.12`):** Down (expected; planned R320 not connected yet).

### Unidentified / Legacy Addresses

- **`192.168.5.4`:** Ping **UP** (ARP `lladdr 94:83:c4:42:34:03`, `STALE`). Still occupying the reserved `.1`–`.20` infrastructure block. Identify on Astraspring/DHCP/router and either document or move into `.21`–`.254`.
- **`192.168.5.2`:** Down (leftover `ip name-server` on Astracap).

---

## Offline / Planned Servers & Client Workstations

- **`nova` (`192.168.5.7`):** Down (expected, physically disconnected). Config in `hosts/nova/default.nix` remains as a clean OptiPlex 7050 Wings template.
- **`zenith` (`192.168.5.9`):** Down (expected, planned). `hosts/zenith/default.nix` still has `useDHCP = lib.mkDefault true` and no `hardware.nix` / `disko.nix` yet — complete those before first install.
- **`sally` (`192.168.5.16`) & `sally-iDRAC` (`192.168.5.12`):** Down (expected, planned PowerEdge R320). Not yet added to `flake.nix`.
- **`ph-nixos` (laptop):** Client workstation using `nixos/` + `nixos/gnome/` + `nixos/yubikey.nix` + `users/prestonh`. No homelab services. **Broken in current flake (`nix eval` fails):** `services.yubikey-agent.enable` (`nixos/yubikey.nix`) conflicts with GNOME's `services.gnome.gcr-ssh-agent.enable` on nixpkgs `c4761e9` — disable one before rebuilding `ph-nixos`. (Also inherits the harmless `boot.kernelParams` bug from `nixos/default.nix`.)
- **`ph-nixos-wsl` (WSL2):** Dev environment using `nixos-wsl`, `wsl-ssh-agent.nix` (Bitwarden Windows agent), `wsl-clipboard.nix`, `librelane.nix`, and `users/prestonh` (UID forced to `1001`). Cleanly disables NetworkManager, ssh-agent, and systemd-boot.
- **Tailscale peers:** `desktop` (`100.90.147.103`, offline 69 days) and `ph-01` (`100.76.103.79`, offline 30 days).

---

## Prioritized Fleet Action Plan

1. **Done (2027-01-01):** Marked `elara` as `disconnected` / disabled in monitoring, NFS, and Caddy; fixed `ph-nixos` SSH agent conflict (`nixos/yubikey.nix`).
2. **High:** Commit/push `/etc/nixos` and redeploy `mars` and `crux` from `origin/main` (clears `mars` false-positive git drift + AIDE baseline + updates both hosts; reboot when convenient to activate kernels `6.18.58` / `6.18.65`).
3. **Medium:** Adjust Astracap's BGP `maximum-prefix` (or `ace`'s `maxPrefixes`) to stop the 6-hourly `%BGP-4-MAXPFX` warning; monitor `Gi0/0` for further WAN flaps.
4. **Medium:** Enable `homelab.security.cisco.backup.enable` on `ace` after creating `secrets/cisco.yaml`.
5. **Low:** Identify `192.168.5.4`, remove stale `192.168.5.2` from Astracap, and continue working down the [October security audit](./security-audit.md) *Needs owner action* list (Astracap WAN hardening, Astraquasar IOS-XE/AAA, iDRAC hardening, VLAN segmentation).
