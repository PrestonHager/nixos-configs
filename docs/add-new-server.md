# Add a new server (NixOS live ISO / `nixos-anywhere`)

This guide covers booting a new bare-metal server or VM from a NixOS live ISO and provisioning it into the homelab using either:

1. **The GUI generator at [`onboard.prestonhager.com`](https://onboard.prestonhager.com) → _Add server_** (LAN/VPN-only, Keycloak `admin` login) — generates flake-ready `hosts/<name>/` configs, a custom expiring `bootstrap.sh` link, exact `nixos-anywhere` commands, and a role-tailored integration checklist.
2. **The direct GitHub script** (`scripts/bootstrap-minimal.sh`) + `nixos-anywhere` from `ace`.

```mermaid
flowchart LR
  A["1. Configure roles in\nonboard.prestonhager.com\n(Add server tab)"] --> B["2. Download bundle\n& commit hosts/&lt;name&gt;/\n+ ace integration"]
  A --> C["3. Boot NixOS live ISO\nrun curl .../bootstrap.sh"]
  C --> D["Inspect NIC &amp;\n/dev/disk/by-id/"]
  D --> E["Optional stage0 install\n(DHCP + SSH root keys)"]
  B --> F["4. Run nixos-anywhere\nfrom ace (/etc/nixos)"]
  E --> F
  F --> G["5. Add host age key to\nnixos-secrets &amp; verify"]
```

---

## Reusable role modules

New hosts compose roles by importing small, independent NixOS modules instead of copying a monolithic host template:

| Role | Module | What it configures |
|------|--------|--------------------|
| **Coolify deploy server** | `nixos/coolify-node.nix` | `coolify@ace` SSH key, `git`/`curl`/`jq`, `coolify-ingress` (`DOCKER-USER` firewall allowing `ace` → `:80` and optional `allowLanPorts`), `containerEgress` allowances for DNS and `coolify-sentinel`. |
| **Pterodactyl Wings node** | `nixos/pterodactyl-node.nix` | `pterodactyl-wings` binary, `pterodactyl` user/group, `wings.service`, `pterodactyl-config-perms` timer, local MariaDB (`127.0.0.1:3306`), read-only NFS cert mount (`/mnt/pterodactyl-share`), `link-letsencrypt`, TCP `443`/`2022`. |
| **Docker runtime** | `virtualisation.docker` | Shared by both Coolify and Wings (`liveRestore = true`, optional weekly `autoPrune`). |
| **Keycloak server SSO** | `nixos/auth/sso-login.nix` | `opkssh` SSH logins and `phadmin` break-glass account. |
| **Security & monitoring** | `nixos/security` + `nixos/monitoring/promtail.nix` | Declarative SSH keys, firewall, container egress isolation, `node_exporter`, and Loki log shipping. |

> **Legacy hosts unchanged:** `crux`, `elara`, `nova`, and `zenith` continue using `hosts/pterodactyl-nodes/default.nix`. New Wings-only or combo hosts should use `nixos/pterodactyl-node.nix` so you never have to edit the legacy hostname maps in `hosts/pterodactyl-nodes/{nfs,link-letsencrypt}.nix`.

### Co-hosting Pterodactyl Wings + Coolify on one node

A single server can run both roles safely:
- Both share the host Docker daemon with `liveRestore = true` (game servers and Coolify apps survive rebuilds).
- `nixos/security/container-egress.nix` deduplicates overlapping container bridges (`pterodactyl0`, `docker0`, `br+`).
- **Important firewall note (`allowLanPorts`):** `coolify-ingress` drops new LAN connections to Docker-published ports except `ace` → `:80` (Traefik). Wings API (`:443`) and SFTP (`:2022`) bind on the host itself and always work, **but LAN players joining a game container directly on the node's IP will be blocked unless you list those ports in `allowLanPorts`:**

```nix
homelab.coolifyNode = {
  address = "192.168.5.17";
  lanInterface = "eno1";
  allowLanPorts = [
    { proto = "tcp"; port = "25565:25599"; } # Minecraft Java
    { proto = "udp"; port = "19132:19150"; } # Minecraft Bedrock
    { proto = "udp"; port = "34197"; }       # Factorio
  ];
};
```

The **Combo: Wings + Coolify** preset in `onboard.prestonhager.com` pre-fills this exact setup.

---

## Onboarding planned or disconnected servers (`sally`, `zenith`, `nova`)

In `onboard.prestonhager.com` → **Add server**, click any card under **Onboard a planned / disconnected server** (`sally`, `zenith`, or `nova`) to prefill its reserved IP, hardware profile, and open an interactive **7-step Live-ISO setup walkthrough** (checkbox progress is saved per host in your browser).

| Host | Status | Reserved IP | iDRAC | Existing repo state |
|------|--------|-------------|-------|---------------------|
| [`sally`](../poweredge/sally.md) | `planned` | `192.168.5.16` | `192.168.5.12` | No `hosts/sally/` or flake target yet; PTR for `sally-iDRAC` and monitoring placeholder already exist. Pick any role preset (default: Combo Wings + Coolify). |
| [`zenith`](../pterodactyl-nodes/zenith.md) | `planned` | `192.168.5.9` | — | `#zenith` and `hosts/zenith/default.nix` exist (DHCP, no `hardware.nix`/`disko.nix`). DNS, Keycloak, disabled NFS/Caddy, and `node_fqdn_map` entries already exist. |
| [`nova`](../pterodactyl-nodes/nova.md) | `disconnected` | `192.168.5.7` | — | Complete `hosts/nova/default.nix` using shared OptiPlex 7050 hardware config; reconnecting normally only requires flipping enable/active flags on `ace`. |

Once you generate the bundle in step 2, the walkthrough automatically fills in the live-ISO `curl` command, the `nixos-anywhere` command, the `ssh-to-age` command, and the verification commands for that host.

---

## Option A: Using `onboard.prestonhager.com` (recommended)

1. Open **[`https://onboard.prestonhager.com`](https://onboard.prestonhager.com)** (LAN, tailnet, or WireGuard VPN) and sign in with a Keycloak `admin` account.
2. Select the **Add server** tab.
3. Click a starting preset:
   - **Combo: Wings + Coolify**
   - **Pterodactyl Wings only**
   - **Coolify deploy server only**
   - **Base node (SSH + monitoring)**
   Then toggle any individual role or option (MariaDB, NFS cert mount, `cifs-utils`, Docker `autoPrune`, SSO, security, Promtail, `node_exporter`, extra TCP/UDP ports, extra SSH keys).
4. Fill in host identity, static IPv4 (`192.168.5.x`), LAN interface (e.g. `eno1` or `enp0s31f6`), optional iDRAC IP, boot mode (**UEFI** or **Legacy BIOS / GRUB**), swap size, and disk path.
   - Leave **`disko.enableConfig = true` unchecked** (default `false`) so future `nixos-rebuild switch` runs never touch partitions while `nixos-anywhere` still reads `disko.devices`.
5. Click **Generate config & bootstrap link**.
   - Nothing in `/etc/nixos` or on any disk is modified automatically.
   - You get:
     - An **expiring (1h / 6h / 24h) LAN/VPN-only download link** (`https://onboard.prestonhager.com/dl/<token>/bootstrap.sh`)
     - A downloadable **`<host>-config.tar.gz`** bundle containing `hosts/<host>/{default,disko,hardware}.nix`, `bootstrap.sh`, and `INTEGRATION.md`
     - Exact copy-paste commands for the live ISO and `nixos-anywhere`
     - Active bundle management with one-click **Revoke**

---

## Option B: Direct GitHub live-ISO script

If you don't need the GUI generator, pull `scripts/bootstrap-minimal.sh` straight from GitHub on a booted NixOS live ISO:

```bash
curl -fsSL https://raw.githubusercontent.com/PrestonHager/nixos-configs/main/scripts/bootstrap-minimal.sh -o /tmp/bootstrap.sh
sudo bash /tmp/bootstrap.sh \
  --hostname <name>-bootstrap \
  --swap 8G \
  -k "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIAZG4s8GtqKZoahIUsFwbXsMnuUrrlSDmN2nzt39pDiS bootstrap@homelab"
```

The script detects UEFI vs. legacy BIOS, prompts for a disk to wipe, installs a minimal NixOS with DHCP on all Ethernet NICs + SSH root access, and prints the DHCP addresses for `nixos-anywhere`.

> **Tip (Dell iDRAC virtual media):** As seen during [`mars`](../poweredge/mars.md)'s install, virtual media can hit intermittent read errors. Prefer a USB drive or append `copytoram` to the ISO kernel command line.

---

## Pushing the config with `nixos-anywhere`

1. First run `bootstrap.sh` on the live ISO to inspect:
   - The real LAN NIC name (`ip -br link`) → update `networking.interfaces.<iface>` in `hosts/<name>/default.nix`
   - The stable disk path (`ls -l /dev/disk/by-id/`) → update `disko.devices.disk.main.device` in `hosts/<name>/disko.nix`
   - Boot mode (`uefi` vs `bios`) → confirm `hosts/<name>/default.nix` and `disko.nix` match
2. Copy `hosts/<name>/{default,disko,hardware}.nix` into `/etc/nixos/hosts/<name>/` and stage them so flakes see the files:
   ```bash
   git add -N hosts/<name>
   ```
3. Add the host entry to `flake.nix` under `outputs.nixosConfigurations`:
   ```nix
   <name> = nixpkgs.lib.nixosSystem {
     specialArgs = { inherit inputs; };
     modules = defaultModules ++ [
       ./hosts/<name>
     ];
   };
   ```
4. From `ace` (or your admin workstation) inside `/etc/nixos`, run `nixos-anywhere`. Using `--generate-hardware-config` writes the real `hardware.nix` automatically:
   ```bash
   nix run github:nix-community/nixos-anywhere -- \
     --flake /etc/nixos#<name> \
     --generate-hardware-config nixos-generate-config ./hosts/<name>/hardware.nix \
     --target-host root@<LIVE-OR-STAGE0-IP>
   ```
   > **Note:** On a combo/fresh host that also needs `sops-nix` secrets on first boot, either decrypt after adding the host's age key (step below) and run `nixos-rebuild switch --flake /etc/nixos#<name> --target-host root@<STATIC-IP>`, or copy the host SSH key before running `nixos-anywhere`.

5. Ongoing updates from `ace`:
   ```bash
   nixos-rebuild switch --flake /etc/nixos#<name> --target-host root@<STATIC-IP>
   ```

---

## Network integration checklist on `ace`

The `INTEGRATION.md` file inside every `onboard.prestonhager.com` bundle pre-fills these snippets for your exact hostname, IP, and roles:

### Always (all hosts)
- **`flake.nix`**: add `<name>` under `outputs.nixosConfigurations`.
- **`nixos/containers/technitium-zones.nix`**: add `<name>` to `internalHosts`, `reverseHosts`, and `prestonhagerHosts` (bump `internalSerial` / `publicSerial`).
- **`nixos/auth/keycloak-lib.nix`**: add `"<name>"` to `serverHosts` (if SSO enabled) and create group `srv-<name>` in Keycloak.
- **`nixos/monitoring/lan-servers.nix`**: add `<name>` with `lifecycle` (`active` / `planned` / `disconnected`), `nodeExporter`, and TCP probes (`:22`, plus `:80` for Coolify and `:443`/`:2022` for Wings).
- **`nixos-secrets` age key**: capture the new host's SSH public key as an age recipient, add it to `.sops.yaml` (for `secrets/users.yaml`, home-manager secrets, and `secrets/pterodactyl.yaml` if Wings MariaDB is enabled), run `sops updatekeys`, push, run `nix flake update nix-secrets` on `ace`, and redeploy `<name>`:
  ```bash
  ssh-keyscan -t ed25519 <STATIC-IP> 2>/dev/null | nix run nixpkgs#ssh-to-age
  ```

### If Coolify deploy server is enabled
- **`nixos/containers/coolify-edge.nix`**: add `"<STATIC-IP>"` to `nodes` and `"<name>"` to `COOLIFY_EDGE_DENY_LABELS`.
- **`nixos/containers/coolify-sso.nix`**: add `<name>` and `"<STATIC-IP>"` to `serverCnameMap` (default target: `ip1.lc1.nm.us.prestonhager.com`) so Coolify's Add/Edit domain modal prompts the right CNAME.
- **Coolify UI / DB registration** (see [Coolify](../ace/coolify.md)): add server using key `crux-deploy` (`coolify@ace`), mark `is_reachable`/`is_usable` (Coolify rejects `ID=nixos`), and ensure `coolify-proxy` sets `--entrypoints.http.forwardedHeaders.trustedIPs=192.168.5.5/32`.

### If Pterodactyl Wings is enabled
- **`nixos/caddy/lib.nix`**: add `<name> = { ip = "<STATIC-IP>"; enable = true; };` to `wingsNodes`.
- **`nixos/caddy/acme-dns.nix`**: add `"<name>.lc1.nm.us.prestonhager.com"` to `cloudflareHosts`.
- **`nixos/nfs/default.nix`**: add `<name>` to `nodes` and `activeNodes`.
- **`nixos/containers/pterodactyl-blueprint-extensions-configure.nix`**: add `"<node_id>"` and `"default_<name>"` to `node_fqdn_map`.
- **Pterodactyl Panel**: create the Node with FQDN `<name>.lc1.nm.us.prestonhager.com`, write `/etc/pterodactyl/config.yml` on `<name>`, and restart `wings.service`.

---

## Verify after install

```bash
ssh root@<STATIC-IP> 'nixos-version; systemctl is-active docker wings promtail'
dig @192.168.5.5 <name>.internal.prestonhager.com +short

# On Coolify / combo nodes:
ssh root@<STATIC-IP> 'iptables -S coolify-ingress; iptables -S homelab-ctr-egress'
```

## Related

- [One repo, many hosts](hosts-and-branches.md)
- [Mars (Coolify deploy server)](../poweredge/mars.md)
- [Elara (Wings node)](../pterodactyl-nodes/elara.md)
- [Coolify](../ace/coolify.md)
- [Pterodactyl Panel](../ace/pterodactyl.md)
- [Server logins (Keycloak)](sso-login.md)
