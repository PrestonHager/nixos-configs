# Hydrodactyl — Port Forward / NAT (Implementation)

> **Hydrodactyl.** Both panels have run Hydrodactyl since 2026-10-26. This feature's PHP (the flake input `pterodactyl-port-forward`) is loaded by the native addon in `plugins/hydrodactyl/app/Addons/PortForward`, with a React server tab (Servers → Port Forward) and a settings page (Admin → Extensions → Port Forward). The Blueprint packaging described below is no longer used on either panel, and its Nix modules have been removed (see git history).


**Status:** Implemented (v1.0.0, live NAT when router key deployed)  
**Branch:** `dell-poweredge-r730xd`  
**Panel:** https://panel.prestonhager.com  
**Plan:** [pterodactyl-plugin-port-forward-plan.md](./pterodactyl-plugin-port-forward-plan.md)

---

## What was built

| Component | Path | Notes |
|-----------|------|-------|
| Blueprint extension | `plugins/pterodactyl-blueprint-port-forward/` | Identifier `portforward` |
| IOS NAT builder | `.../Cisco/NatRule.php` | Static NAT line generation |
| SSH client | `.../Ssh/SshClient.php` | OpenSSH in panel container; legacy KEX for IOS 15.7 |
| Router service | `.../RouterNatService.php` | Validate, apply, audit |
| Queue jobs | `ApplyNatJob`, `RemoveNatJob` | Async NAT apply/remove |
| Audit log | `portforward_audit_log` table | IOS commands + stdout (truncated) |
| Nix install | `nixos/containers/pterodactyl-blueprint.nix` | Installs alongside dnsrecords |
| SSH config | `nixos/containers/pterodactyl-extensions.nix` | Drop-in config for Astracap |

### Default safety

- **Extension disabled** in schema until `pterodactyl-blueprint-extensions-configure.service` enables it (or admin enables manually)
- **Dry-run ON** until sops key `pterodactyl-router-ssh-key` is mounted — then configure service sets **dry-run OFF** (production panel only)
- The **test panel** never gets the router key and is always dry-run (see [pterodactyl-test-blueprint.md](./pterodactyl-test-blueprint.md#extension-secrets))
- Blocked ports: 22, 80, 443, 3380
- Allowed range: 1024–65535

### Finding extensions in the panel

Blueprint does **not** add a top-level “Blueprint” sidebar item for custom extensions. After install, open:

| Location | What you see |
|----------|----------------|
| **Admin → Extensions** | Blueprint framework settings |
| **Admin → Extensions → DNS Records** | Technitium/Cloudflare DNS extension |
| **Admin → Extensions → Port Forward** | NAT automation settings |
| **Admin → Servers → View server** | **DNS** and **Network / NAT** tabs (when extensions enabled) |

Requires **root admin** (`root_admin=1`). SSO users need Keycloak group `pterodactyl_admin`.

See **[Usage guide](./pterodactyl-extensions-user-guide.md)** for step-by-step instructions (prerequisites, dry-run vs live NAT, server workflow, troubleshooting).

### Event hooks

- `Server\Installed` → `ApplyNatJob` (when `auto_forward_on_install` enabled)
- `Server\Deleting` → `RemoveNatJob` (when `auto_remove_on_delete` enabled)

### Node → IP mapping

| Node | Default LAN IP |
|------|----------------|
| crux | 192.168.5.6 |
| nova | 192.168.5.7 |

Override via **Node IP map** JSON in extension settings (`{"1": "192.168.5.6", ...}`).

---

## Deploy

```bash
cd /etc/nixos
git fetch origin dell-poweredge-r730xd
git reset --hard origin/dell-poweredge-r730xd
sudo nixos-rebuild switch --flake .#ace
sudo systemctl restart pterodactyl-blueprint-install.service
sudo systemctl restart pterodactyl-blueprint-extensions-configure.service
sudo podman exec pterodactyl php /var/www/pterodactyl/artisan migrate --force
```

### Router SSH key (one-time on ace)

Generate a **2048-bit RSA** key (IOS 15.x rejects 4096-bit keys in `ip ssh pubkey-chain`), add it to nix-secrets as `pterodactyl-router-ssh-key` (see [Secrets](#secrets-not-in-git)), rebuild ace. `pterodactyl-blueprint-extensions-env.service` (`nixos/containers/pterodactyl-extensions.nix`) copies the key into the panel container.

The helper scripts used here were removed in commit `572c200`: `ace-pterodactyl-router-ssh-deploy.sh` (generate key + sops + rebuild), `get-cisco-enable.ps1`, `astracap-setup-pterofwd.py` (serial console) and `astracap-setup-pterofwd-ssh.py`. Recover one with `git show 572c200^:scripts/<name>`, for example:

```bash
git -C /etc/nixos show 572c200^:scripts/ace-pterodactyl-router-ssh-deploy.sh > /tmp/ace-pterodactyl-router-ssh-deploy.sh
sudo bash /tmp/ace-pterodactyl-router-ssh-deploy.sh /path/to/pterodactyl-router-ssh-key
```

Authorize the public key on Astracap for user **`pterofwd`** (serial console recommended), with the recovered workstation scripts in a checkout of the repo:

```powershell
git restore --source=572c200^ -- scripts/get-cisco-enable.ps1 scripts/astracap-setup-pterofwd.py
$env:CISCO_ENABLE_PASSWORD = (& scripts/get-cisco-enable.ps1)
$env:PTEROFWD_PUBKEY = "C:\path\to\pterofwd_astracap.pub"
$env:ASTRACAP_SERIAL_PORT = "COM6"   # USB console adapter
python scripts/astracap-setup-pterofwd.py
Remove-Item Env:CISCO_ENABLE_PASSWORD
```

SSH-based alternative (when console unavailable, may require manual IOS `key-string` paste): recover `astracap-setup-pterofwd-ssh.py` the same way and run it with the same environment variables (without `ASTRACAP_SERIAL_PORT`). Or paste the key under `ip ssh pubkey-chain` → `username pterofwd` by hand.

Verify from ace panel container:

```bash
podman exec pterodactyl ssh -F /pterodactyl/secrets/portforward-ssh-config astracap "show ip interface brief"
```

Mount router SSH key via sops (see Secrets). Extension appears under **Admin → Extensions → Port Forward**.

---

## Secrets (not in git)

| Secret | sops key in `pterodactyl.yaml` | Host path | Container path |
|--------|----------------------------------|-----------|----------------|
| Router SSH private key | `pterodactyl-router-ssh-key` | `/run/secrets/pterodactyl-router-ssh-key` | `/pterodactyl/secrets/pterodactyl-router-ssh-key` |
| SSH config | Nix-generated | `/pterodactyl/secrets/portforward-ssh-config` | same (bind mount) |
| Technitium API token (optional) | `pterodactyl-technitium-api-token` | `/run/secrets/...` | `/pterodactyl/secrets/pterodactyl-technitium-api-token` |

Env vars written to `/pterodactyl/secrets/blueprint-extensions.env`:

| Env var | When set |
|---------|----------|
| `PORTFORWARD_SSH_KEY_FILE` | Router key present |
| `PORTFORWARD_SSH_CONFIG_FILE` | Always |
| `TECHNITIUM_API_TOKEN_FILE` | Technitium token present |

Add to nix-secrets (`secrets/containers/pterodactyl.yaml`, **do not commit plaintext keys to nixos-configs**):

```yaml
pterodactyl-router-ssh-key: |
  -----BEGIN OPENSSH PRIVATE KEY-----
  ...
  -----END OPENSSH PRIVATE KEY-----
```

The old `ace-pterodactyl-router-ssh-deploy.sh` did this automatically; it was removed in commit `572c200` (recovery above).

Router SSH user: **`pterofwd`** (dedicated automation account; pubkey in `ip ssh pubkey-chain`).

---

## IOS command format

```text
ip nat inside source static tcp 192.168.5.6 25565 interface GigabitEthernet0/0 25565
```

Removal: prefix with `no `.

Since extension v1.0.4, after every successful add or remove (not in dry-run) the extension opens a second SSH session and runs `write memory`, so rules survive a router reload. Removing all of a server's mappings (server deleted) saves once at the end. The save is logged in the audit log as action `save`; it counts as failed unless the router output contains `[OK]`. A failed save leaves the rule live in running-config, and the API returns an error saying the change will be lost on a reload — run `write memory` on the router by hand, or retry the change.

---

## Test case TC-PF-1 — Dry-run command builder

### Setup

1. Port Forward extension installed
2. Dry-run **enabled**, extension **enabled**
3. SSH key **not required** for this test

### Execution

1. Admin → Extensions → Port Forward → enable extension, keep dry-run on → Save
2. Admin → Servers → View test server → **Network / NAT** tab → **Forward primary allocation**
3. Check audit log: `GET /extensions/portforward/admin/audit` (or DB table)

### Expected deliverables

- Mapping row with status `dry_run`
- Audit entry with action `dry_run` and IOS commands containing `ip nat inside source static`
- No `save` audit entry (dry-run never runs `write memory`)
- No change on router (`show running-config | include ip nat inside source static` unchanged)

### Interpretation

| Result | Meaning |
|--------|---------|
| Audit shows IOS lines | Command builder working |
| Status `active` with dry-run on | Bug — dry-run should not mark active |
| 422 error | Port policy blocked (e.g. port 80) or extension disabled |

---

## Test case TC-PF-2 — Live NAT apply (manual)

### Setup

1. Dry-run **disabled**
2. Router SSH key mounted; test connection succeeds
3. Test port e.g. 25570 on crux server (not in blocked list)

### Execution

1. Create mapping TCP 25570 → 25570 from server Network tab
2. On ace: `ssh astracap "show running-config | include 25570"` and `ssh astracap "show startup-config | include 25570"` (both show the line)
3. Audit log has an `apply` entry followed by a successful `save` entry
4. External: `nc -vz 98.249.78.62 25570` (if ISP path allows)

### Troubleshooting

```bash
# SSH from panel pod
sudo podman exec -it pterodactyl sh -c 'ssh -F /pterodactyl/secrets/portforward-ssh-config astracap "show ip interface brief"'

# Audit
sudo podman exec pterodactyl php artisan tinker --execute="DB::table('portforward_audit_log')->orderByDesc('id')->limit(5)->get();"
```

---

## Known limitations (v1)

- UDP + TCP same port requires two explicit mappings
- No WAN ACL permit-line management
- SSH apply not verified in CI; test on ace before disabling dry-run in production
- `pterofwd` must land at privilege 15, which needs both `username pterofwd privilege 15` and VTY exec authorization; without them `configure terminal` fails and live NAT cannot apply. See [Astracap → Automation account](../shared/network-astracap.md#automation-account-pterofwd). `coolify-edge-nat` uses the same account and key.

---

## References

- [network-astracap-router.md](../shared/network-astracap.md)
- [network-ssh-ace.md](../shared/network-ssh.md)
- [pterodactyl-plugin-dns-records.md](./pterodactyl-plugin-dns-records.md)
