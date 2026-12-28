# Astracap (Cisco 2911 router)

LAN gateway and edge router for `192.168.5.0/24`. Documented from live IOS **15.7(3)M8** (`show running-config`, interface/route/NAT/DHCP/CDP output via SSH, June 2026). Secrets are omitted; only configuration intent is recorded.

SSH access: [Network & SSH / Bitwarden](./network-ssh.md). Homelab overview: [Network topology](network-topology.md).

## Role

| Function | Detail |
|----------|--------|
| Default gateway | `192.168.5.1` on LAN |
| WAN | `GigabitEthernet0/0` — DHCP from ISP modem (`10.0.0.0/24` observed) |
| LAN | `GigabitEthernet0/2` — `192.168.5.1/24`, NAT inside |
| DHCP server | Pool **LAN-Pool** for `192.168.5.0/24` |
| DNS for clients | DHCP option: **192.168.5.5** (Technitium on ace) only; the `1.1.1.1` fallback was removed 2026-10-27 because Apple devices used it and got the non-hairpinned WAN IP |
| NAT | PAT (overload) for all LAN hosts; static TCP **80/443** to **192.168.5.5** (ace) |
| Management | SSH (publickey only for `prestonh`); VTY restricted by ACL 1 (LAN only) |

## Logical diagram

```mermaid
flowchart TB
  Internet["Internet / ISP"]
  Modem["Cable modem<br/>10.0.0.1 gateway"]
  WAN["Gi0/0 WAN_to_Modem<br/>DHCP outside NAT"]
  LAN["Gi0/2 LAN_192.168.5.0<br/>192.168.5.1 inside NAT"]
  Switch["Astraquasar switch<br/>192.168.5.3"]
  Ace["ace 192.168.5.5<br/>Technitium DNS, Caddy, services"]
  Clients["DHCP clients .21-.254"]

  Internet --> Modem --> WAN
  WAN --> Astracap{{"Astracap<br/>NAT + DHCP"}}
  Astracap --> LAN
  LAN --> Switch
  Switch --> Ace
  Switch --> Clients
  Astracap -.->|"static NAT :80 :443"| Ace
```

## Interfaces

| Interface | Description | IP | NAT | Status (typical) |
|-----------|-------------|-----|-----|------------------|
| `GigabitEthernet0/0` | WAN_to_Modem | DHCP (e.g. `10.0.0.145`) | outside | up |
| `GigabitEthernet0/2` | LAN_192.168.5.0 | `192.168.5.1/24` static | inside | up |
| `GigabitEthernet0/1` | — | unassigned | — | admin down |
| `GigabitEthernet0/0/0` | — | unassigned | — | admin down |
| `Embedded-Service-Engine0/0` | — | unassigned | — | admin down |

Default route: **`0.0.0.0/0` via DHCP** on WAN (learned gateway `10.0.0.1`).

## DHCP

| Setting | Value |
|---------|--------|
| Pool name | `LAN-Pool` |
| Network | `192.168.5.0 /255.255.255.0` |
| Excluded | `192.168.5.1`–`192.168.5.20` (infrastructure / static range) — **DHCP pool floor is `.21`** |
| Default router | `192.168.5.1` |
| Domain name | `home.internal` |
| DNS servers | `192.168.5.5` |
| Lease | 7 days |

Static examples in the excluded range: ace `.5`, crux `.6`, nova `.7`, elara `.8`, zenith `.9`, **ace iDRAC `.10`**, **mars iDRAC `.11`**, sally iDRAC `.12`, mars `.15`, sally `.16` (see [network-topology.md](network-topology.md)).

Clients should use **Technitium on ace** (`192.168.5.5`) as primary DNS; see [DNS on ace](./dns.md).

Router IOS also has **`ip name-server 192.168.5.2`** and **`192.168.5.5`** and **`ip dns server`** enabled (router can answer/cache DNS for its own lookups).

## NAT and firewall

| Rule | Purpose |
|------|---------|
| `access-list 1` | Permits `192.168.5.0/24` (used for NAT source and VTY inbound filter) |
| Dynamic NAT | `ip nat inside source list 1 interface Gi0/0 overload` — all LAN → WAN PAT |
| Static NAT | TCP **80** and **443** on WAN interface → **192.168.5.5:80/443** (published web/TLS on ace) |
| Static NAT (automated) | `ip nat inside source static <tcp\|udp> 192.168.5.15 <port> interface GigabitEthernet0/0 <port>` — ports Coolify apps publish on mars, written and removed by `coolify-edge-nat` on ace ([Coolify](../ace/coolify.md#routing-traffic-to-apps)); game ports to Wings nodes come from the [Hydrodactyl port-forward addon](../ace/pterodactyl-plugin-port-forward.md). Both tools run `write memory` after each change, so the lines are in startup-config. |

No extended ACLs on data-plane interfaces in the documented config; edge filtering is primarily NAT + VTY `access-class 1`.

Addresses AbuseIPDB scores ≥ 95% malicious are blackholed via BGP routes from ace, plus loose uRPF on `Gi0/0`: [AbuseIPDB blackhole](network-abuseipdb-blackhole.md). The router side is an owner step.

## Physical / CDP

| Local | Remote | Notes |
|-------|--------|-------|
| `GigabitEthernet0/2` | Astraquasar `GigabitEthernet2/0/1` | Only CDP neighbor; switch at `192.168.5.3` |

## Management and authentication

| Item | Configuration |
|------|----------------|
| Hostname | `Astracap` |
| AAA | `aaa authentication login LOCAL-USERS local` |
| Privileged user | `prestonh` privilege 15 ([REDACTED] password secret) |
| Enable | [REDACTED] secret/password configured |
| SSH | Version 2; **publickey-only** authentication; authorized key for `prestonh` via `ip ssh pubkey-chain` ([REDACTED]) |
| VTY | `transport input ssh`; `access-class 1 in`; login via LOCAL-USERS |

Console/AUX lines use default-style settings; no remote telnet on VTY.

### Automation account `pterofwd`

`pterofwd` is the key-only account that ace uses to change NAT: the Hydrodactyl port-forward addon and `coolify-edge-nat` (Coolify app ports). The private key is `pterodactyl-router-ssh-key` in nix-secrets (`secrets/containers/pterodactyl.yaml`), readable by root and the panel only; the public half is under `ip ssh pubkey-chain` → `username pterofwd`.

Both tools send `show running-config | include ^ip nat inside source static`, `configure terminal` and `write memory` on stdin, so the account must land at **privilege 15** when it logs in. `username pterofwd privilege 15` (set 2026-10-20) is not enough on its own: with only `aaa authentication login` configured, IOS starts every VTY session at level 1 (`Astracap>`) whatever the username's privilege, which is also why `prestonh` has to type `enable`. Exec authorization makes the username's level apply:

```text
configure terminal
 aaa authorization exec VTY-EXEC local
 line vty 0 15
  authorization exec VTY-EXEC
end
write memory
```

After this `prestonh` also lands at `Astracap#` directly. Verify from ace by running the NAT job's `ExecStart` (see `systemctl cat coolify-edge-nat`) with `--dry-run --recheck 0` once an app publishes a port, or check the `Astracap#` prompt with `ssh -F <the unit's COOLIFY_EDGE_ROUTER_SSH_CONFIG> astracap`.

## WAN auto-reset, logging and time

Set up on 2026-12-27 after the [WAN outages](incident-2026-12-23-wan-outage.md). It lives only in the router's config, not in Nix.

| Piece | What it does |
|-------|--------------|
| `WAN-AUTOHEAL` (EEM applet) | Every 4 minutes pings `1.1.1.1`, then `8.8.8.8`. If both fail four checks in a row, a minute apart, it runs `WAN-BOUNCE`. It repeats for as long as the WAN is down. |
| `WAN-BOUNCE` (EEM applet) | Appends the clock, DHCP lease, ARP and interface state to `flash0:wan-heal.log`, shuts `Gi0/0` for 5 seconds for a fresh lease and ARP, then logs whether the WAN came back. The LAN stays up. |
| Syslog | To ace, UDP 514: `/var/log/cisco-syslog/cisco.log`. The router's own buffer is 64000 bytes. |
| NTP | `162.159.200.1` and `162.159.200.123` (Cloudflare), time zone MST/MDT |

Tested on 2026-12-27 with an unreachable target: the reset took the WAN down for about 12 seconds.

- See resets: `grep WAN-BOUNCE /var/log/cisco-syslog/cisco.log` on ace, `more flash0:wan-heal.log` on the router.
- Reset by hand: `event manager run WAN-BOUNCE`.
- Turn it off, for example before working on the modem: `configure terminal`, then `no event manager applet WAN-AUTOHEAL`.
- Config from before this change: `flash0:pre-autoheal-20261227.cfg`.
- `ipbasek9` has no `ip sla icmp-echo`, and EEM counters and contexts do not carry over between runs here, so each run does all its checks itself.

## Hardware / software

- **Model:** CISCO2911/K9 (4× GE + 1× channelized T1/E1 port)
- **IOS:** 15.7(3)M8
- **Licenses:** ipbasek9 permanent; security/UC/data packages not active

## Operational notes

- WAN address is **DHCP**; public services rely on ISP forwarding or CNAME to **`ip1.lc1.nm.us.prestonhager.com`** (`98.249.78.62`) hitting static NAT on ace.
- Re-fetch config: `ssh astracap` then `enable` → `show running-config` (do not paste secrets into git).
- Switch documentation: [Astraquasar](./network-astraquasar.md).
