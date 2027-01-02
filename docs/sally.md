# Sally (PowerEdge R320)

Dell PowerEdge **R320** host. Paired with a dedicated iDRAC OOB interface.

| Field | Value |
|-------|-------|
| Hostname | `sally` (planned) |
| Host OS IPv4 | **`192.168.5.16/24`** static (reserved; **not connected yet**) |
| iDRAC IPv4 | **`192.168.5.12/24`** — [sally iDRAC](sally-idrac.md) |
| Gateway | `192.168.5.1` |
| Hardware | Dell PowerEdge R320 |
| Role | TBD (OS / flake not deployed yet) |
| WAN | None — LAN / outbound PAT only unless Astracap NAT is added |

## Status (Aug 2026)

| Path | State |
|------|-------|
| iDRAC | Not connected |
| Host NIC / OS | Not connected |

When cabling, label Astraquasar ports (e.g. `Sally_iDRAC` / `Sally`) and update [network-astraquasar-switch.md](../shared/network-astraquasar.md) + [network-topology.md](../shared/network-topology.md).

> **2027-01-01 check:** Both `sally` (`192.168.5.16`) and `sally-iDRAC` (`192.168.5.12`) remain down (expected; not yet connected or added to `flake.nix`). See [Network & Fleet Review (2027-01-01)](../shared/network-review-2027-01-01.md).
