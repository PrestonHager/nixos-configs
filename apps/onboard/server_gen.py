#!/usr/bin/env python3
"""Generate NixOS host configs, live-ISO bootstrap scripts, and integration
checklists for adding new homelab servers via onboard.prestonhager.com.

Stdlib only. Does not modify /etc/nixos or run remote commands: it emits
reviewable files, expiring LAN-only download bundles, and exact commands.
"""

from __future__ import annotations

import io
import ipaddress
import json
import pathlib
import re
import secrets
import tarfile
import threading
import time

HOSTNAME_RE = re.compile(r"^[a-z][a-z0-9-]{0,31}$")
IFACE_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,15}$")
DISK_RE = re.compile(r"^/dev/[a-zA-Z0-9/_.:-]+$")
DOMAIN_RE = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+$")
SWAP_RE = re.compile(r"^(none|[0-9]{1,3}[MG])$")
PORT_SPEC_RE = re.compile(r"^[0-9]{1,5}(:[0-9]{1,5})?$")
SSH_KEY_RE = re.compile(r"^(?:[^\r\n]*\s)?(ssh-ed25519|ssh-rsa|ecdsa-sha2-[a-z0-9-]+|sk-ssh-ed25519@openssh\.com)\s+[A-Za-z0-9+/=]+(?:\s+[^\r\n]*)?$")
TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{24,64}$")

DEFAULT_ACE_IP = "192.168.5.5"
DEFAULT_BOOTSTRAP_PUBKEY = (
    "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIAZG4s8GtqKZoahIUsFwbXsMnuUrrlSDmN2nzt39pDiS bootstrap@homelab"
)
DEFAULT_ACE_DEPLOY_PUBKEY = (
    'from="192.168.5.5",no-port-forwarding,no-agent-forwarding,no-X11-forwarding '
    "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIDEMydexGEchoOPoh8jDiecyTkmgj/Tfxap7U+lQQfPW "
    "root@ace (nixos-configs automation)"
)

KNOWN_HOSTS: dict[str, dict[str, str]] = {
    "ace": {"ip": "192.168.5.5", "role": "Primary services host", "status": "active"},
    "crux": {"ip": "192.168.5.6", "role": "Wings node (Dell OptiPlex)", "status": "active"},
    "nova": {"ip": "192.168.5.7", "role": "Wings node (Dell OptiPlex 7050)", "status": "disconnected"},
    "elara": {"ip": "192.168.5.8", "role": "Wings node (Dell OptiPlex)", "status": "active"},
    "zenith": {"ip": "192.168.5.9", "role": "Wings node (Dell OptiPlex)", "status": "planned"},
    "mars": {"ip": "192.168.5.15", "role": "PowerEdge R410, Coolify deploy server", "status": "active"},
    "sally": {"ip": "192.168.5.16", "role": "PowerEdge R320", "status": "planned"},
}

PLANNED_SERVERS: list[dict] = [
    {
        "id": "sally",
        "hostname": "sally",
        "ip": "192.168.5.16",
        "idracIp": "192.168.5.12",
        "gateway": "192.168.5.1",
        "lanInterface": "eno1",
        "bootMode": "uefi",
        "swapSize": "8G",
        "lifecycle": "planned",
        "description": "PowerEdge R320",
        "defaultPreset": "combo-wings-coolify",
        "hasFlakeConfig": False,
        "docsUrl": "https://serverdocs.prestonhager.com/poweredge/sally.html",
        "idracDocsUrl": "https://serverdocs.prestonhager.com/poweredge/sally-idrac.html",
        "hardwareNotes": "Verify boot mode (UEFI vs Legacy BIOS) and NIC name (likely eno1) in the live ISO. For Dell iDRAC virtual media, prefer USB or boot with copytoram to avoid read errors.",
        "alreadyConfigured": [
            "Reverse DNS PTR reserved for sally-iDRAC (192.168.5.12) in technitium-zones.nix",
            "Monitoring placeholder entry in nixos/monitoring/lan-servers.nix (lifecycle = \"planned\")",
            "ServerDocs pages: poweredge/sally.html and poweredge/sally-idrac.html",
        ],
        "repoTodo": [
            "Add hosts/sally/{default,disko,hardware}.nix and add sally to flake.nix",
            "Add sally (192.168.5.16) to technitium-zones.nix (internalHosts, reverseHosts, prestonhagerHosts) and bump serials",
            "Add \"sally\" to nixos/auth/keycloak-lib.nix (if SSO enabled) and create Keycloak group srv-sally",
            "Flip lifecycle = \"active\" in nixos/monitoring/lan-servers.nix and update probes for selected roles",
            "Label Astraquasar switch ports (Sally / Sally_iDRAC) and update network-astraquasar.md",
        ],
    },
    {
        "id": "zenith",
        "hostname": "zenith",
        "ip": "192.168.5.9",
        "idracIp": "",
        "gateway": "192.168.5.1",
        "lanInterface": "eno1",
        "bootMode": "uefi",
        "swapSize": "8G",
        "lifecycle": "planned",
        "description": "Dell OptiPlex — Wings node",
        "defaultPreset": "wings-only",
        "hasFlakeConfig": True,
        "docsUrl": "https://serverdocs.prestonhager.com/pterodactyl-nodes/zenith.html",
        "idracDocsUrl": "",
        "hardwareNotes": "zenith already has #zenith in flake.nix (hosts/pterodactyl-nodes + hosts/zenith/default.nix), currently using DHCP with no hardware.nix or disko.nix. If enabling Coolify too, switch it to import nixos/pterodactyl-node.nix + nixos/coolify-node.nix instead of the legacy hosts/pterodactyl-nodes tree.",
        "alreadyConfigured": [
            "Flake output #zenith and hosts/zenith/default.nix (DHCP)",
            "DNS records in technitium-zones.nix (zenith + zenith.lc1.nm.us + PTR .9)",
            "Keycloak serverHosts entry (srv-zenith) in nixos/auth/keycloak-lib.nix",
            "Disabled Wings entries in caddy/lib.nix, nfs/default.nix, and node_fqdn_map",
            "Monitoring entry in nixos/monitoring/lan-servers.nix (lifecycle = \"planned\")",
        ],
        "repoTodo": [
            "Add hosts/zenith/hardware.nix and hosts/zenith/disko.nix, and pin static IP 192.168.5.9/24",
            "Enable zenith in nixos/caddy/lib.nix (wingsNodes.zenith.enable = true)",
            "Add \"zenith\" to activeNodes in nixos/nfs/default.nix",
            "Add \"zenith.lc1.nm.us.prestonhager.com\" to cloudflareHosts in nixos/caddy/acme-dns.nix",
            "Flip lifecycle = \"active\" in nixos/monitoring/lan-servers.nix",
        ],
    },
    {
        "id": "nova",
        "hostname": "nova",
        "ip": "192.168.5.7",
        "idracIp": "",
        "gateway": "192.168.5.1",
        "lanInterface": "enp0s31f6",
        "bootMode": "uefi",
        "swapSize": "8G",
        "lifecycle": "disconnected",
        "description": "Dell OptiPlex 7050 — Wings node (currently disconnected)",
        "defaultPreset": "wings-only",
        "hasFlakeConfig": True,
        "docsUrl": "https://serverdocs.prestonhager.com/pterodactyl-nodes/nova.html",
        "idracDocsUrl": "",
        "hardwareNotes": "nova already has a complete hosts/nova/default.nix using hardware/dell-optiplex-7050/hardware-configuration.nix. Reconnecting it normally only needs power/Ethernet and flipping enable/active flags on ace.",
        "alreadyConfigured": [
            "Flake output #nova and hosts/nova/default.nix (static 192.168.5.7 on enp0s31f6)",
            "Shared Dell OptiPlex 7050 hardware-configuration.nix",
            "DNS records, Keycloak srv-nova, NFS/Caddy entries (disabled), and node_fqdn_map",
        ],
        "repoTodo": [
            "Verify disk layout if reinstalling with nixos-anywhere (add hosts/nova/disko.nix)",
            "Enable nova in nixos/caddy/lib.nix and add \"nova\" to activeNodes in nixos/nfs/default.nix",
            "Add \"nova.lc1.nm.us.prestonhager.com\" to cloudflareHosts in nixos/caddy/acme-dns.nix",
            "Flip lifecycle = \"active\" in nixos/monitoring/lan-servers.nix",
        ],
    },
]

PRESETS: list[dict] = [
    {
        "id": "combo-wings-coolify",
        "name": "Combo: Wings + Coolify",
        "description": "Game servers (Pterodactyl Wings) and web app hosting (Coolify) sharing one Docker host.",
        "roles": {
            "wings": True,
            "coolify": True,
            "docker": True,
            "sso": True,
            "security": True,
            "promtail": True,
            "nodeExporter": True,
        },
        "allowLanPorts": "tcp:25565:25599\nudp:19132:19150\nudp:34197",
    },
    {
        "id": "wings-only",
        "name": "Pterodactyl Wings only",
        "description": "Dedicated game-server daemon node (Docker + MariaDB + NFS cert mount).",
        "roles": {
            "wings": True,
            "coolify": False,
            "docker": True,
            "sso": True,
            "security": True,
            "promtail": True,
            "nodeExporter": True,
        },
        "allowLanPorts": "",
    },
    {
        "id": "coolify-only",
        "name": "Coolify deploy server only",
        "description": "Dedicated Coolify app build/deploy server (like mars).",
        "roles": {
            "wings": False,
            "coolify": True,
            "docker": True,
            "sso": True,
            "security": True,
            "promtail": True,
            "nodeExporter": True,
        },
        "allowLanPorts": "",
    },
    {
        "id": "base-node",
        "name": "Base node (SSH + monitoring)",
        "description": "Minimal hardened NixOS host with SSO logins, security agents, and Loki/Prometheus.",
        "roles": {
            "wings": False,
            "coolify": False,
            "docker": False,
            "sso": True,
            "security": True,
            "promtail": True,
            "nodeExporter": True,
        },
        "allowLanPorts": "",
    },
]

_bundle_lock = threading.Lock()


def _nix_str(val: str) -> str:
    """Quote a string safely for Nix double-quoted string literal."""
    return json.dumps(val)


def _nix_indented_str(val: str) -> str:
    """Quote a string safely for Nix ''...'' literal (single line)."""
    return "''" + val.replace("''", "'''") + "''"


def _sh_single_quote(val: str) -> str:
    return "'" + val.replace("'", "'\"'\"'") + "'"


def _parse_ports_list(raw: str | list | None) -> list[int]:
    if raw is None:
        return []
    tokens: list[str] = []
    if isinstance(raw, list):
        tokens = [str(x).strip() for x in raw]
    else:
        tokens = re.split(r"[\s,;]+", str(raw).strip())
    ports: list[int] = []
    for tok in tokens:
        if not tok:
            continue
        if not tok.isdigit():
            raise ValueError(f"Invalid port number: {tok!r}")
        p = int(tok)
        if not (1 <= p <= 65535):
            raise ValueError(f"Port out of range (1-65535): {p}")
        if p not in ports:
            ports.append(p)
    return sorted(ports)


def _parse_lan_ports(raw: str | list | None) -> list[dict[str, str]]:
    """Parse entries like 'tcp:25565:25599', 'udp:34197', or '25565' (defaults tcp)."""
    if raw is None:
        return []
    items: list[str] = []
    if isinstance(raw, list):
        items = [str(x).strip() for x in raw]
    else:
        items = re.split(r"[\r\n,;]+", str(raw).strip())
    out: list[dict[str, str]] = []
    for item in items:
        if not item:
            continue
        parts = item.split(":", 1)
        if parts[0].lower() in ("tcp", "udp") and len(parts) == 2:
            proto = parts[0].lower()
            spec = parts[1].strip()
        else:
            proto = "tcp"
            spec = item
        if not PORT_SPEC_RE.match(spec):
            raise ValueError(f"Invalid LAN port rule {item!r} (expected e.g. tcp:25565:25599 or udp:34197)")
        nums = [int(x) for x in spec.split(":")]
        if any(not (1 <= n <= 65535) for n in nums):
            raise ValueError(f"Port out of range in {item!r}")
        if len(nums) == 2 and nums[0] > nums[1]:
            raise ValueError(f"Port range start > end in {item!r}")
        out.append({"proto": proto, "port": spec})
    return out


def _validate_ipv4(val: str, label: str, required: bool = True) -> str:
    s = str(val or "").strip()
    if not s:
        if required:
            raise ValueError(f"{label} is required")
        return ""
    try:
        addr = ipaddress.IPv4Address(s)
    except ipaddress.AddressValueError as exc:
        raise ValueError(f"Invalid IPv4 for {label}: {s!r}") from exc
    return str(addr)


def validate_spec(raw: dict) -> dict:
    hostname = str(raw.get("hostname") or "").strip().lower()
    if not HOSTNAME_RE.match(hostname):
        raise ValueError("Hostname must match ^[a-z][a-z0-9-]{0,31}$")

    ip = _validate_ipv4(raw.get("ip", ""), "IPv4 address", required=True)
    prefix_length = int(raw.get("prefixLength") or 24)
    if not (8 <= prefix_length <= 32):
        raise ValueError("Prefix length must be between 8 and 32")

    gateway = _validate_ipv4(raw.get("gateway") or "192.168.5.1", "gateway", required=True)
    idrac_ip = _validate_ipv4(raw.get("idracIp") or "", "iDRAC IPv4", required=False)

    ns_raw = raw.get("nameservers")
    if isinstance(ns_raw, list):
        ns_tokens = [str(x).strip() for x in ns_raw if str(x).strip()]
    else:
        ns_tokens = [t for t in re.split(r"[\s,;]+", str(ns_raw or "192.168.5.5 1.1.1.1").strip()) if t]
    nameservers = [_validate_ipv4(t, "nameserver", required=True) for t in ns_tokens]
    if not nameservers:
        nameservers = [DEFAULT_ACE_IP, "1.1.1.1"]

    lan_iface = str(raw.get("lanInterface") or "eno1").strip()
    if not IFACE_RE.match(lan_iface):
        raise ValueError(f"Invalid interface name: {lan_iface!r}")

    boot_mode = str(raw.get("bootMode") or "uefi").strip().lower()
    if boot_mode not in ("uefi", "bios"):
        raise ValueError("Boot mode must be 'uefi' or 'bios'")

    disk = str(raw.get("disk") or "/dev/disk/by-id/REPLACE_WITH_DISK_BY_ID").strip()
    if not DISK_RE.match(disk):
        raise ValueError(f"Invalid disk path: {disk!r}")

    swap_size = str(raw.get("swapSize") or "8G").strip()
    if not SWAP_RE.match(swap_size):
        raise ValueError("Swap size must be 'none' or like '4G', '8G', '512M'")

    lifecycle = str(raw.get("lifecycle") or "active").strip().lower()
    if lifecycle not in ("active", "planned", "disconnected"):
        raise ValueError("Lifecycle must be active, planned, or disconnected")

    description = " ".join(str(raw.get("description") or "").split())[:120]

    roles_in = raw.get("roles") or {}
    wings = bool(roles_in.get("wings", False))
    coolify = bool(roles_in.get("coolify", False))
    docker = bool(roles_in.get("docker", False)) or wings or coolify
    sso = bool(roles_in.get("sso", True))
    security = bool(roles_in.get("security", True))
    promtail = bool(roles_in.get("promtail", True))
    node_exporter = bool(roles_in.get("nodeExporter", True))

    opts = raw.get("options") or {}
    disko_enable_config = bool(opts.get("diskoEnableConfig", False))
    sops_host_key_only = bool(opts.get("sopsHostKeyOnly", True))
    docker_auto_prune = bool(opts.get("dockerAutoPrune", True))
    wings_domain = str(opts.get("wingsDomain") or f"{hostname}.lc1.nm.us.prestonhager.com").strip().lower()
    if wings and not DOMAIN_RE.match(wings_domain):
        raise ValueError(f"Invalid Wings domain: {wings_domain!r}")
    wings_mariadb = bool(opts.get("wingsMariaDB", True))
    wings_nfs_certs = bool(opts.get("wingsNfsCerts", True))
    wings_cifs = bool(opts.get("wingsCifs", False))
    coolify_cname = str(opts.get("coolifyCname") or "ip1.lc1.nm.us.prestonhager.com").strip().lower()
    if coolify and not DOMAIN_RE.match(coolify_cname):
        raise ValueError(f"Invalid Coolify CNAME target: {coolify_cname!r}")

    allow_lan_ports = _parse_lan_ports(raw.get("allowLanPorts"))
    extra_tcp = _parse_ports_list(raw.get("extraTcpPorts"))
    extra_udp = _parse_ports_list(raw.get("extraUdpPorts"))

    extra_keys_raw = str(raw.get("extraSshKeys") or "").strip()
    extra_keys: list[str] = []
    for line in extra_keys_raw.splitlines():
        k = line.strip()
        if not k or k.startswith("#"):
            continue
        if not SSH_KEY_RE.match(k):
            raise ValueError(f"Invalid SSH public key: {k[:48]!r}")
        extra_keys.append(k)

    ttl_hours = int(raw.get("bundleTtlHours") or 6)
    ttl_hours = max(1, min(24, ttl_hours))

    # Collision warnings (non-fatal so admins can regenerate existing hosts).
    warnings: list[str] = []
    known = KNOWN_HOSTS.get(hostname)
    if known:
        if known.get("status") in ("planned", "disconnected"):
            warnings.append(
                f"Onboarding {known['status']} host '{hostname}' (reserved IP {known['ip']}). "
                "Follow the step-by-step walkthrough to update its repo entries and mark it active."
            )
        else:
            warnings.append(f"Hostname '{hostname}' is already active in KNOWN_HOSTS ({known['ip']}).")
    for hname, info in KNOWN_HOSTS.items():
        if info["ip"] == ip and hname != hostname:
            warnings.append(f"IP {ip} is already assigned to '{hname}' ({info['role']}).")
    if coolify and wings and not allow_lan_ports:
        warnings.append(
            "Wings + Coolify are both enabled with no LAN game-port exceptions. "
            "Coolify's coolify-ingress drops LAN traffic to Docker-published ports except ace:80; "
            "add allowLanPorts if LAN players should connect directly."
        )
    if disk.endswith("REPLACE_WITH_DISK_BY_ID"):
        warnings.append("disko.nix uses a placeholder disk path. Run bootstrap.sh on the live ISO to inspect /dev/disk/by-id/.")

    if not description:
        parts = []
        if wings:
            parts.append("Pterodactyl Wings")
        if coolify:
            parts.append("Coolify deploy server")
        if not parts:
            parts.append("General NixOS node")
        description = " + ".join(parts)

    return {
        "hostname": hostname,
        "ip": ip,
        "prefixLength": prefix_length,
        "gateway": gateway,
        "nameservers": nameservers,
        "lanInterface": lan_iface,
        "idracIp": idrac_ip,
        "bootMode": boot_mode,
        "disk": disk,
        "swapSize": swap_size,
        "lifecycle": lifecycle,
        "description": description,
        "roles": {
            "wings": wings,
            "coolify": coolify,
            "docker": docker,
            "sso": sso,
            "security": security,
            "promtail": promtail,
            "nodeExporter": node_exporter,
        },
        "options": {
            "diskoEnableConfig": disko_enable_config,
            "sopsHostKeyOnly": sops_host_key_only,
            "dockerAutoPrune": docker_auto_prune,
            "wingsDomain": wings_domain,
            "wingsMariaDB": wings_mariadb,
            "wingsNfsCerts": wings_nfs_certs,
            "wingsCifs": wings_cifs,
            "coolifyCname": coolify_cname,
        },
        "allowLanPorts": allow_lan_ports,
        "extraTcpPorts": extra_tcp,
        "extraUdpPorts": extra_udp,
        "extraSshKeys": extra_keys,
        "bundleTtlHours": ttl_hours,
        "warnings": warnings,
    }


def render_disko_nix(spec: dict) -> str:
    hostname = spec["hostname"]
    boot_mode = spec["bootMode"]
    disk = spec["disk"]
    swap = spec["swapSize"]

    if boot_mode == "uefi":
        parts = [
            """          ESP = {
            size = "512M";
            type = "EF00";
            content = {
              type = "filesystem";
              format = "vfat";
              mountpoint = "/boot";
              mountOptions = [ "umask=0077" ];
            };
          };"""
        ]
        note = "UEFI host: GPT with 512M ESP (/boot)"
    else:
        parts = [
            """          bios = {
            size = "1M";
            type = "EF02";
          };"""
        ]
        note = "Legacy BIOS host: GPT with 1M EF02 BIOS boot partition for GRUB"

    if swap != "none":
        parts.append(
            f"""          swap = {{
            size = {_nix_str(swap)};
            content = {{ type = "swap"; }};
          }};"""
        )

    parts.append(
        """          root = {
            size = "100%";
            content = {
              type = "filesystem";
              format = "ext4";
              mountpoint = "/";
            };
          };"""
    )

    parts_text = "\n".join(parts)
    return f"""# Disk layout for {hostname} (generated by onboard.prestonhager.com)
# {note}.
# Verify `device` with `ls -l /dev/disk/by-id/` before running nixos-anywhere.
{{
  disko.devices.disk.main = {{
    type = "disk";
    device = {_nix_str(disk)};
    content = {{
      type = "gpt";
      partitions = {{
{parts_text}
      }};
    }};
  }};
}}
"""


def render_hardware_nix(spec: dict) -> str:
    hostname = spec["hostname"]
    return f"""# Hardware stub for {hostname} (generated by onboard.prestonhager.com).
# Replace this file by running nixos-anywhere with:
#   --generate-hardware-config nixos-generate-config ./hosts/{hostname}/hardware.nix
# or on the live ISO:
#   nixos-generate-config --show-hardware-config
{{ config, lib, modulesPath, ... }}:

{{
  imports = [
    (modulesPath + "/installer/scan/not-detected.nix")
  ];

  nixpkgs.hostPlatform = lib.mkDefault "x86_64-linux";
}}
"""


def render_host_default_nix(spec: dict) -> str:
    hostname = spec["hostname"]
    ip = spec["ip"]
    iface = spec["lanInterface"]
    roles = spec["roles"]
    opts = spec["options"]

    imports = [
        "inputs.disko.nixosModules.disko",
        "./disko.nix",
        "./hardware.nix",
        "../../nixos",
    ]
    if roles["security"]:
        imports.append("../../nixos/security")
    if roles["promtail"]:
        imports.append("../../nixos/monitoring/promtail.nix")
    if roles["coolify"]:
        imports.append("../../nixos/coolify-node.nix")
    if roles["wings"]:
        imports.append("../../nixos/pterodactyl-node.nix")
    if roles["sso"]:
        imports.append("../../nixos/auth/sso-login.nix")

    imports_nix = "\n    ".join(imports)

    blocks: list[str] = []

    if not opts["diskoEnableConfig"]:
        blocks.append(
            """  # Keep disko.devices in git for nixos-anywhere; never format on switch.
  disko.enableConfig = false;"""
        )

    if spec["bootMode"] == "bios":
        blocks.append(
            """  # Legacy BIOS (no UEFI): use GRUB instead of systemd-boot.
  boot.loader.grub.enable = true;
  boot.loader.systemd-boot.enable = lib.mkForce false;
  boot.loader.efi.canTouchEfiVariables = lib.mkForce false;"""
        )

    ns_nix = " ".join(_nix_str(x) for x in spec["nameservers"])
    tcp_ports = sorted(set([22] + spec["extraTcpPorts"]))
    udp_ports = spec["extraUdpPorts"]
    fw_lines = ["      enable = true;", f"      allowedTCPPorts = [ {' '.join(str(p) for p in tcp_ports)} ];"]
    if udp_ports:
        fw_lines.append(f"      allowedUDPPorts = [ {' '.join(str(p) for p in udp_ports)} ];")
    fw_nix = "\n".join(fw_lines)

    blocks.append(
        f"""  networking = {{
    hostName = {_nix_str(hostname)};
    useDHCP = false;
    interfaces.{iface} = {{
      useDHCP = false;
      ipv4.addresses = [{{
        address = {_nix_str(ip)};
        prefixLength = {spec['prefixLength']};
      }}];
    }};
    defaultGateway = {_nix_str(spec['gateway'])};
    nameservers = [ {ns_nix} ];
    hosts = {{
      "{DEFAULT_ACE_IP}" = [
        "panel.prestonhager.com"
        "ace.internal.prestonhager.com"
      ];
      {_nix_str(ip)} = [ {_nix_str(f"{hostname}.internal.prestonhager.com")} ];
    }};
    firewall = {{
{fw_nix}
    }};
  }};"""
    )

    if opts["sopsHostKeyOnly"]:
        blocks.append(
            """  # Only the host SSH key decrypts sops on this node (no /var/lib/sops/age/keys.txt).
  sops.age.keyFile = lib.mkForce null;"""
        )

    if roles["coolify"]:
        if spec["allowLanPorts"]:
            lan_items = "\n".join(
                f'      {{ proto = {_nix_str(r["proto"])}; port = {_nix_str(r["port"])}; }}'
                for r in spec["allowLanPorts"]
            )
            lan_block = f"\n    allowLanPorts = [\n{lan_items}\n    ];"
        else:
            lan_block = ""
        blocks.append(
            f"""  homelab.coolifyNode = {{
    address = {_nix_str(ip)};
    lanInterface = {_nix_str(iface)};{lan_block}
  }};"""
        )

    if roles["wings"]:
        blocks.append(
            f"""  homelab.pterodactylNode = {{
    enable = true;
    domain = {_nix_str(opts['wingsDomain'])};
    nfsExport = {_nix_str(f"ace.internal.prestonhager.com:/export/pterodactyl-{hostname}")};
    mountNfsCerts = {"true" if opts['wingsNfsCerts'] else "false"};
    enableMariaDB = {"true" if opts['wingsMariaDB'] else "false"};
    enableCifs = {"true" if opts['wingsCifs'] else "false"};
  }};"""
        )

    if roles["docker"]:
        if opts["dockerAutoPrune"]:
            prune_block = """
    autoPrune = {
      enable = true;
      dates = "weekly";
      flags = [ "--filter" "until=168h" ];
    };"""
        else:
            prune_block = ""
        blocks.append(
            f"""  virtualisation.docker = {{
    enable = true;
    liveRestore = true;{prune_block}
  }};"""
        )

    extra_key_defs = ""
    extra_key_refs = ""
    if spec["extraSshKeys"]:
        lines = [f"    {_nix_indented_str(k)}" for k in spec["extraSshKeys"]]
        extra_key_defs = "\n  extraPubkeys = [\n" + "\n".join(lines) + "\n  ];"
        extra_key_refs = " ++ extraPubkeys"

    auth_lines = [
        """  services.openssh = {
    enable = true;
    settings = {
      PasswordAuthentication = false;
      KbdInteractiveAuthentication = false;
      PermitRootLogin = "prohibit-password";
    };
  };

  users.users.root.openssh.authorizedKeys.keys = [ bootstrapPubkey aceDeployPubkey ]""" + extra_key_refs + ";"
    ]
    if roles["sso"]:
        auth_lines.append(
            """  homelab.sso = {
    enable = true;
    breakGlass.keys = [ bootstrapPubkey ];
  };"""
        )
    if roles["security"]:
        auth_lines.append("  homelab.security.ssh.declarativeKeysOnly = true;")
    blocks.append("\n\n".join(auth_lines))

    if roles["security"]:
        ne_line = "" if roles["nodeExporter"] else "\n    nodeExporter.enable = false;"
        blocks.append(
            f"""  homelab.security = {{
    enable = true;
    hostName = config.networking.hostName;
    role = "node";
    phase2.enable = true;
    promtail.enable = {"true" if roles['promtail'] else "false"};{ne_line}
  }};"""
        )

    body = "\n\n".join(blocks)
    return f"""# {hostname}: {spec['description']}
# Generated by onboard.prestonhager.com. Review before committing.
{{ config, inputs, lib, pkgs, ... }}:

let
  bootstrapPubkey =
    {_nix_str(DEFAULT_BOOTSTRAP_PUBKEY)};
  aceDeployPubkey =
    {_nix_indented_str(DEFAULT_ACE_DEPLOY_PUBKEY)};{extra_key_defs}
in
{{
  imports = [
    {imports_nix}
  ];

{body}
}}
"""


def render_bootstrap_script(spec: dict, public_url: str, token: str) -> str:
    hostname = spec["hostname"]
    ip = spec["ip"]
    boot_mode = spec["bootMode"]
    swap = spec["swapSize"]
    keys = [DEFAULT_BOOTSTRAP_PUBKEY] + spec["extraSshKeys"]
    keys_bash = "\n".join(f"  {_sh_single_quote(k)}" for k in keys)

    role_tags = [k for k, v in spec["roles"].items() if v]
    role_summary = ", ".join(role_tags) if role_tags else "base"

    swap_arg = f'  --swap {_sh_single_quote(swap)} \\\n' if swap != "none" else ""

    return f"""#!/usr/bin/env bash
# Live-ISO stage0 bootstrap for NixOS server: {hostname} ({ip})
# Generated by onboard.prestonhager.com ({public_url})
# Roles: {role_summary}
#
# Run on a booted NixOS live ISO (USB/PXE/virtual media):
#   curl -fsSL {public_url}/dl/{token}/bootstrap.sh | sudo bash
#
# This installs a minimal NixOS with DHCP + SSH root keys so nixos-anywhere
# (or nixos-rebuild) can push the real flake config from ace or your laptop.
set -euo pipefail

HOST={_sh_single_quote(hostname)}
TARGET_IP={_sh_single_quote(ip)}
EXPECTED_BOOT={_sh_single_quote(boot_mode)}
SWAP_SIZE={_sh_single_quote(swap)}

SSH_KEYS=(
{keys_bash}
)

if [[ "$(id -u)" -ne 0 ]]; then
  echo "ERROR: run as root (sudo bash)" >&2
  exit 1
fi

ACTUAL_BOOT="bios"
[[ -d /sys/firmware/efi ]] && ACTUAL_BOOT="uefi"
echo "=================================================================="
echo " Hager Homelab · Stage0 Bootstrap for $HOST ($TARGET_IP)"
echo " Expected boot mode: $EXPECTED_BOOT | Detected boot mode: $ACTUAL_BOOT"
echo "=================================================================="
if [[ "$ACTUAL_BOOT" != "$EXPECTED_BOOT" ]]; then
  echo "WARNING: boot mode mismatch ($ACTUAL_BOOT vs $EXPECTED_BOOT)." >&2
  echo "Make sure hosts/$HOST/default.nix and disko.nix match $ACTUAL_BOOT!" >&2
fi

echo
echo "==> Detected network interfaces (note the LAN NIC name for hosts/$HOST/default.nix):"
ip -br link show | awk '$1 != "lo" {{print "  " $1 "  (" $2 ")  " $3}}'
ip -4 -o addr show scope global 2>/dev/null | awk '{{print "  IP: " $2 " -> " $4}}' || true

echo
echo "==> Available disks and stable /dev/disk/by-id/ paths (for hosts/$HOST/disko.nix):"
lsblk -d -o NAME,SIZE,TRAN,MODEL
echo
ls -l /dev/disk/by-id/ 2>/dev/null | grep -vE 'part[0-9]|-part' | awk '{{print "  " $9 " -> " $11}}' || true

echo
if [[ -t 0 ]]; then
  read -r -p "Run minimal stage0 install onto a disk now? [y/N]: " DO_INSTALL
else
  DO_INSTALL="n"
  echo "Non-interactive stdin detected; download & run locally to format a disk:"
  echo "  curl -fsSL {public_url}/dl/{token}/bootstrap.sh -o /tmp/bootstrap.sh && sudo bash /tmp/bootstrap.sh"
fi

if [[ "${{DO_INSTALL,,}}" != "y" ]]; then
  echo
  echo "Exiting without modifying disks."
  echo "When ready for nixos-anywhere directly against the live ISO (no reboot needed):"
  echo "  1. Ensure root SSH works from ace (or copy ~/.ssh/authorized_keys):"
  echo "       mkdir -p /root/.ssh && chmod 700 /root/.ssh"
  echo "       printf '%s\\n' '${{SSH_KEYS[0]}}' >> /root/.ssh/authorized_keys"
  echo "  2. From ace (/etc/nixos), run:"
  echo "       nix run github:nix-community/nixos-anywhere -- \\\\"
  echo "         --flake /etc/nixos#$HOST \\\\"
  echo "         --generate-hardware-config nixos-generate-config ./hosts/$HOST/hardware.nix \\\\"
  echo "         --target-host root@<LIVE-ISO-IP>"
  exit 0
fi

# Delegate disk partitioning & minimal NixOS install to repo script if reachable,
# otherwise download directly from GitHub or onboard bundle.
STAGE0_TMP="$(mktemp)"
trap 'rm -f "$STAGE0_TMP"' EXIT
if ! curl -fsSL https://raw.githubusercontent.com/PrestonHager/nixos-configs/main/scripts/bootstrap-minimal.sh -o "$STAGE0_TMP"; then
  echo "ERROR: could not download scripts/bootstrap-minimal.sh from GitHub." >&2
  exit 1
fi

KEY_ARGS=()
for k in "${{SSH_KEYS[@]}}"; do
  KEY_ARGS+=(-k "$k")
done

read -r -p "Target disk path (e.g. /dev/sda or /dev/nvme0n1): " TARGET_DISK
if [[ ! -b "$TARGET_DISK" ]]; then
  echo "ERROR: $TARGET_DISK is not a block device." >&2
  exit 1
fi

bash "$STAGE0_TMP" \\
  --disk "$TARGET_DISK" \\
  --hostname "$HOST-bootstrap" \\
{swap_arg}  "${{KEY_ARGS[@]}}"

echo
echo "==> Done! Reboot, find the DHCP lease, then run from ace (/etc/nixos):"
echo "  nix run github:nix-community/nixos-anywhere -- \\\\"
echo "    --flake /etc/nixos#$HOST \\\\"
echo "    --generate-hardware-config nixos-generate-config ./hosts/$HOST/hardware.nix \\\\"
echo "    --target-host root@<STAGE0-IP>"
"""


def render_integration_md(spec: dict) -> str:
    h = spec["hostname"]
    ip = spec["ip"]
    last_octet = ip.split(".")[-1]
    roles = spec["roles"]
    opts = spec["options"]
    role_labels = []
    if roles["wings"]:
        role_labels.append("Pterodactyl Wings")
    if roles["coolify"]:
        role_labels.append("Coolify deploy server")
    if not role_labels:
        role_labels.append("Base NixOS node")
    role_summary = " + ".join(role_labels)

    planned_info = next((p for p in PLANNED_SERVERS if p["hostname"] == h), None)
    planned_block: list[str] = []
    if planned_info:
        planned_block.append(f"## Planned host status: `{planned_info['lifecycle']}`")
        if planned_info.get("hardwareNotes"):
            planned_block.append(f"> **Hardware note:** {planned_info['hardwareNotes']}")
        if planned_info.get("alreadyConfigured"):
            planned_block.append("\nAlready in `/etc/nixos`:")
            planned_block.extend(f"- {item}" for item in planned_info["alreadyConfigured"])
        if planned_info.get("repoTodo"):
            planned_block.append("\nSpecific items to finish for `" + h + "`:")
            planned_block.extend(f"- [ ] {item}" for item in planned_info["repoTodo"])
        planned_block.append("")

    sections = [
        f"# Integration Checklist for `{h}` ({ip})",
        f"**Roles:** {role_summary}  \n**Lifecycle:** `{spec['lifecycle']}`  \n**Boot mode:** `{spec['bootMode']}`  \n**NIC:** `{spec['lanInterface']}`",
        "",
    ] + planned_block + [
        "## 1. Add host files to `/etc/nixos`",
        f"Place the generated files in `hosts/{h}/`:",
        f"- `hosts/{h}/default.nix`",
        f"- `hosts/{h}/disko.nix` *(verify `/dev/disk/by-id/...` before running `nixos-anywhere`)*",
        f"- `hosts/{h}/hardware.nix` *(auto-overwritten by `nixos-anywhere --generate-hardware-config`)*",
        "",
        "Stage them so flakes see them: `git add -N hosts/" + h + "`",
        "",
        "## 2. `flake.nix`",
        "Add under `outputs.nixosConfigurations`:",
        "```nix",
        f"""      {h} = nixpkgs.lib.nixosSystem {{
        specialArgs = {{ inherit inputs; }};
        modules = defaultModules ++ [
          ./hosts/{h}
        ];
      }};""",
        "```",
        "",
        "## 3. Technitium LAN DNS (`nixos/containers/technitium-zones.nix`)",
        "Add to `internalHosts`, `reverseHosts`, and `prestonhagerHosts` (bump `internalSerial` / `publicSerial`):",
        "```nix",
        f'  # internalHosts:\n  {h} = "{ip}";',
        f'  # reverseHosts:\n  "{last_octet}" = "{h}.internal.prestonhager.com.";',
        f'  # prestonhagerHosts:\n  {h} = cnameInternal "{h}";',
    ]
    if roles["wings"] or roles["coolify"]:
        sections.append(f'  "{h}.lc1.nm.us" = cnameInternal "{h}";')
    sections.append("```")
    sections.append("")

    if roles["sso"]:
        sections += [
            "## 4. Keycloak server logins (`nixos/auth/keycloak-lib.nix`)",
            f'Add `"{h}"` to `serverHosts`, and create the `srv-{h}` group in Keycloak (or grant users `srv-all`).',
            "",
        ]

    probes = ['{ port = 22; service = "ssh"; role = "management"; }']
    if roles["coolify"]:
        probes.append('{ port = 80; service = "coolify-proxy"; role = "http"; }')
    if roles["wings"]:
        probes.append('{ port = 443; service = "wings"; role = "https"; }')
        probes.append('{ port = 2022; service = "wings-sftp"; role = "sftp"; }')
    probes_nix = "\n      ".join(probes)
    idrac_line = (
        f'\n    idrac = {{ ip = "{spec["idracIp"]}"; docs = "poweredge/{h}-idrac.md"; lifecycle = "{spec["lifecycle"]}"; }};'
        if spec["idracIp"]
        else ""
    )

    sections += [
        "## 5. Monitoring (`nixos/monitoring/lan-servers.nix`)",
        "```nix",
        f"""  {h} = {{
    title = "{h}";
    ip = "{ip}";
    role = "{spec['description']}";
    lifecycle = "{spec['lifecycle']}";
    docs = "shared/add-new-server.html";
    nodeExporter = {"true" if roles['nodeExporter'] else "false"};
    probes = [
      {probes_nix}
    ];{idrac_line}
  }};""",
        "```",
        "",
    ]

    if roles["coolify"]:
        sections += [
            "## 6. Coolify control plane on `ace`",
            f"1. **`nixos/containers/coolify-edge.nix`**: add `\"{ip}\"` to `nodes` (and add `\"{h}\"` to `COOLIFY_EDGE_DENY_LABELS`).",
            "2. **`nixos/containers/coolify-sso.nix`**: add the CNAME hint mapping in `serverCnameMap`:",
            "```nix",
            f'  {h} = "{opts["coolifyCname"]}";',
            f'  "{ip}" = "{opts["coolifyCname"]}";',
            "```",
            "3. **Register server in Coolify** (after first boot): Coolify rejects `ID=nixos`, so add the server with private key `crux-deploy` (`coolify@ace`) and mark `is_reachable`/`is_usable` in `coolify-db` (see `docs/coolify-ace.md`).",
            "4. **Configure `coolify-proxy` trusted IPs**: ensure `--entrypoints.http.forwardedHeaders.trustedIPs=192.168.5.5/32` is set so Traefik trusts `X-Forwarded-*` from `ace`'s Caddy.",
            "",
        ]

    if roles["wings"]:
        sections += [
            "## 7. Pterodactyl Wings on `ace`",
            f"1. **`nixos/caddy/lib.nix`**: add `{h} = {{ ip = \"{ip}\"; enable = true; }};` to `wingsNodes`.",
            f"2. **`nixos/caddy/acme-dns.nix`**: add `\"{opts['wingsDomain']}\"` to `cloudflareHosts`.",
            f"3. **`nixos/nfs/default.nix`**: add `{h} = {{ ip = \"{ip}\"; domain = \"{opts['wingsDomain']}\"; }};` to `nodes` and add `\"{h}\"` to `activeNodes`.",
            f"4. **`nixos/containers/pterodactyl-blueprint-extensions-configure.nix`**: add `\"<node_id>\" => \"{opts['wingsDomain']}\"` and `\"default_{h}\" => \"{opts['wingsDomain']}\"` to `node_fqdn_map`.",
            f"5. **Cloudflare DNS**: ensure `{opts['wingsDomain']}` resolves appropriately (CNAME/A to `ip1.lc1.nm.us.prestonhager.com` or LAN-only via Technitium).",
            f"6. **Pterodactyl Panel**: create the Node in Panel with FQDN `{opts['wingsDomain']}`, copy its generated config into `/etc/pterodactyl/config.yml` on `{h}`, and restart `wings.service`.",
            "",
        ]

    secret_files = "`secrets/users.yaml` (and home-manager secrets)"
    if roles["wings"] and opts["wingsMariaDB"]:
        secret_files += " and `secrets/pterodactyl.yaml`"
    sections += [
        "## 8. `sops-nix` / `nixos-secrets` age key",
        "After the first boot (or using the host SSH key generated on `{h}`):",
        "```bash",
        f"ssh-keyscan -t ed25519 {ip} 2>/dev/null | nix run nixpkgs#ssh-to-age",
        "```",
        f"Add the resulting `age1...` public key to `.sops.yaml` in `nixos-secrets` for {secret_files}, run `sops updatekeys`, commit/push, then run `nix flake update nix-secrets` on `ace` and redeploy `{h}`.",
        "",
        "## 9. Install with `nixos-anywhere` & verify",
        "```bash",
        "nix run github:nix-community/nixos-anywhere -- \\",
        f"  --flake /etc/nixos#{h} \\",
        f"  --generate-hardware-config nixos-generate-config ./hosts/{h}/hardware.nix \\",
        f"  --target-host root@<LIVE-OR-STAGE0-IP>",
        "```",
        "Subsequent updates from `ace`:",
        "```bash",
        f"nixos-rebuild switch --flake /etc/nixos#{h} --target-host root@{ip}",
        "```",
        "Verify:",
        "```bash",
        f"ssh root@{ip} 'nixos-version; systemctl is-active docker"
        + (" wings" if roles["wings"] else "")
        + (" promtail" if roles["promtail"] else "")
        + "'",
        f"dig @192.168.5.5 {h}.internal.prestonhager.com +short",
        "```",
    ]
    return "\n".join(sections) + "\n"


def render_commands(spec: dict, public_url: str, token: str) -> dict[str, str]:
    h = spec["hostname"]
    ip = spec["ip"]
    return {
        "liveIsoCurl": f"curl -fsSL {public_url}/dl/{token}/bootstrap.sh | sudo bash",
        "liveIsoDownloadRun": f"curl -fsSL {public_url}/dl/{token}/bootstrap.sh -o /tmp/bootstrap.sh && sudo bash /tmp/bootstrap.sh",
        "liveIsoBundleCurl": f"curl -fsSL {public_url}/dl/{token}/host-files.tar.gz -o /tmp/{h}-bundle.tar.gz",
        "nixosAnywhere": (
            f"nix run github:nix-community/nixos-anywhere -- \\\n"
            f"  --flake /etc/nixos#{h} \\\n"
            f"  --generate-hardware-config nixos-generate-config ./hosts/{h}/hardware.nix \\\n"
            f"  --target-host root@<LIVE-OR-STAGE0-IP>"
        ),
        "rebuildSwitch": f"nixos-rebuild switch --flake /etc/nixos#{h} --target-host root@{ip}",
        "sshToAge": f"ssh-keyscan -t ed25519 {ip} 2>/dev/null | nix run nixpkgs#ssh-to-age",
        "verify": (
            f"ssh root@{ip} 'nixos-version; systemctl is-active"
            + (" docker" if spec["roles"]["docker"] else "")
            + (" wings" if spec["roles"]["wings"] else "")
            + (" promtail" if spec["roles"]["promtail"] else "")
            + "'\n"
            + f"dig @192.168.5.5 {h}.internal.prestonhager.com +short"
        ),
    }


def _bundles_dir(data_dir: pathlib.Path) -> pathlib.Path:
    d = data_dir / "server-bundles"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _cleanup_expired(data_dir: pathlib.Path) -> None:
    now = time.time()
    d = _bundles_dir(data_dir)
    for f in d.glob("*.json"):
        try:
            obj = json.loads(f.read_text(encoding="utf-8"))
            if float(obj.get("exp") or 0) <= now:
                f.unlink(missing_ok=True)
        except Exception:
            f.unlink(missing_ok=True)


def generate_bundle(raw_spec: dict, data_dir: pathlib.Path, public_url: str, created_by: str) -> dict:
    spec = validate_spec(raw_spec)
    token = secrets.token_urlsafe(24)
    now = time.time()
    exp = now + spec["bundleTtlHours"] * 3600

    h = spec["hostname"]
    files = {
        "bootstrap.sh": render_bootstrap_script(spec, public_url, token),
        f"hosts/{h}/default.nix": render_host_default_nix(spec),
        f"hosts/{h}/disko.nix": render_disko_nix(spec),
        f"hosts/{h}/hardware.nix": render_hardware_nix(spec),
        "INTEGRATION.md": render_integration_md(spec),
    }
    commands = render_commands(spec, public_url, token)

    record = {
        "token": token,
        "hostname": h,
        "ip": spec["ip"],
        "description": spec["description"],
        "createdBy": created_by,
        "createdAt": int(now),
        "exp": int(exp),
        "files": files,
    }

    with _bundle_lock:
        _cleanup_expired(data_dir)
        out_path = _bundles_dir(data_dir) / f"{token}.json"
        tmp = out_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(record), encoding="utf-8")
        tmp.chmod(0o600)
        tmp.replace(out_path)

    return {
        "token": token,
        "expiresAt": int(exp),
        "ttlHours": spec["bundleTtlHours"],
        "spec": spec,
        "files": files,
        "commands": commands,
        "downloads": {
            "bootstrap": f"{public_url}/dl/{token}/bootstrap.sh",
            "tarball": f"{public_url}/dl/{token}/host-files.tar.gz",
            "integration": f"{public_url}/dl/{token}/INTEGRATION.md",
            "defaultNix": f"{public_url}/dl/{token}/hosts/{h}/default.nix",
            "diskoNix": f"{public_url}/dl/{token}/hosts/{h}/disko.nix",
            "hardwareNix": f"{public_url}/dl/{token}/hosts/{h}/hardware.nix",
        },
    }


def load_bundle(data_dir: pathlib.Path, token: str) -> dict | None:
    if not TOKEN_RE.match(token):
        return None
    with _bundle_lock:
        _cleanup_expired(data_dir)
        path = _bundles_dir(data_dir) / f"{token}.json"
        if not path.is_file():
            return None
        try:
            obj = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None
        if float(obj.get("exp") or 0) <= time.time():
            path.unlink(missing_ok=True)
            return None
        return obj


def revoke_bundle(data_dir: pathlib.Path, token: str) -> bool:
    if not TOKEN_RE.match(token):
        return False
    with _bundle_lock:
        path = _bundles_dir(data_dir) / f"{token}.json"
        if path.is_file():
            path.unlink(missing_ok=True)
            return True
        return False


def list_active_bundles(data_dir: pathlib.Path) -> list[dict]:
    with _bundle_lock:
        _cleanup_expired(data_dir)
        out = []
        for f in sorted(_bundles_dir(data_dir).glob("*.json"), reverse=True):
            try:
                obj = json.loads(f.read_text(encoding="utf-8"))
                out.append({
                    "token": obj["token"],
                    "hostname": obj["hostname"],
                    "ip": obj["ip"],
                    "description": obj.get("description", ""),
                    "createdBy": obj.get("createdBy", ""),
                    "createdAt": obj.get("createdAt", 0),
                    "expiresAt": obj.get("exp", 0),
                })
            except Exception:
                continue
        return out


def build_tarball(bundle: dict) -> bytes:
    h = bundle["hostname"]
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for rel_path, content in bundle["files"].items():
            raw = content.encode("utf-8")
            info = tarfile.TarInfo(name=f"{h}-config/{rel_path}")
            info.size = len(raw)
            info.mode = 0o755 if rel_path.endswith(".sh") else 0o644
            info.mtime = int(bundle.get("createdAt") or time.time())
            tf.addfile(info, io.BytesIO(raw))
    return buf.getvalue()
