# Incident report: LAN lost internet access (2026-12-21 and 2026-12-23)

**Status:** resolved by power-cycling Astracap on 2026-12-23 at ~19:42 MST (`show version`: "returned to ROM by power-on").
**Root cause:** partly confirmed. The WAN path past Astracap (Gi0/0 → Xfinity gateway `10.0.0.1` → ISP) stopped passing traffic. The LAN side was healthy the whole time.
**Author:** Claude, from ace's metrics and logs, plus read-only `show` commands run on Astracap at 21:58 MST, after the power cycle (see [Router state after the power cycle](#router-state-after-the-power-cycle)). The log buffer from before the power cycle is gone.

## Summary

Wi-Fi clients had addresses and could ping `192.168.5.1` (Astracap) and `192.168.5.5` (ace), but couldn't reach the internet. You restarted a network device and service came back within about two minutes.

The evidence shows the following:

1. **It happened twice.** An earlier outage, from **Mon 21 Dec 09:28 to Tue 22 Dec 03:45 MST (~18 h 17 min)**, went unnoticed and ended without anyone touching anything. Tonight's outage ran **18:50 to 19:44 MST (~54 min)**.
2. **The device that was restarted was the router (Astracap), not the switch (Astraquasar).** ace's two bond links to the switch never dropped. Only Astracap went dark.
3. **All internet traffic was down, in both directions, not just DNS.** No inbound requests from public IPs reached Caddy for the whole first outage. ace's own outbound connections (Tailscale control, DERP, AbuseIPDB download) all timed out.
4. **Nothing alerted.** No probe checks the internet path, and the LAN DNS probe only checks internal names, so it stayed green.

## Timeline (MST)

| Time | Event | Source |
|------|-------|--------|
| **Mon 21 Dec 09:28:52** | Technitium starts timing out on every query to its forwarders `1.1.1.1` / `1.0.0.1` | `/stor/technitium/logs/2026-12-21.log` |
| 09:30:18 | Tailscale on ace: `control: map response long-poll timed out!` | Loki (ace journal) |
| 10:00 → | ace conntrack climbs from ~600 to 4,000–7,500 entries (retries of unanswered flows) | Prometheus `node_nf_conntrack_entries` |
| 10:00 → 03:00 | **Zero** requests from public IPs reach Caddy (normally tens to hundreds an hour) | `/var/log/caddy/*.log` |
| 21 Dec → 22 Dec | 265,570 failed resolutions logged in total; the two daily logs hit 240 MB and 406 MB | Technitium logs |
| **Tue 22 Dec 03:45:45** | Last upstream failure. Internet returns **with no reboot**: the BGP session ace↔Astracap never dropped | Technitium log, BIRD journal |
| 04:00 | conntrack back to ~500 | Prometheus |
| **Wed 23 Dec 18:50:34** | Technitium upstream timeouts start again | `2026-12-24.log` (UTC filename) |
| 18:52:23 | Tailscale control long-poll times out on ace | journal |
| ~18:54–19:44 | Tailscale traffic on ace rises from ~10 KB/s to 60–300 KB/s, likely you troubleshooting over the tailnet/LAN | Prometheus |
| 19:24:37 | AbuseIPDB blocklist download fails (`Network is unreachable` after an IPv4 timeout). The sync keeps the cached list (works as designed) | `abuseipdb-blackhole-sync` |
| **19:42:49** | BIRD: `astracap: Error: Hold timer expired`, meaning **the router went down** | `bird` journal |
| 19:42–19:44 | Blackbox probe `192.168.5.1:22` fails for 3 min. `192.168.5.3:22` (switch) misses a single scrape | Prometheus |
| **19:44:23** | BGP to Astracap re-established, and in the same second the last upstream DNS failure: **internet restored** | BIRD, Technitium |

## What failed, and what didn't

| Layer | State during outage | Evidence |
|-------|---------------------|----------|
| Wi-Fi AP / switch / L2 | ✅ Up | Clients pinged .1 and .5. ace `eno1`/`eno3` carrier-change counters unchanged. LACP partner stable |
| Astracap LAN side (Gi0/2, DHCP, BGP to ace) | ✅ Up | BGP held through the first outage. Clients kept leases |
| ace / Technitium | ✅ Up, but every recursive answer failed | Internal zones answered (LAN DNS probe green). Every forwarded query timed out |
| **Astracap WAN → Xfinity gateway → ISP** | ❌ **No traffic either way** | No inbound to Caddy. All outbound from ace timed out |

The symptom matches this. Pings to `.1` and `.5` worked because they never leave the LAN. Clients use `192.168.5.5` as their only DNS server. Technitium could still answer internal names but nothing public, so for a Wi-Fi client "the internet" was gone entirely, both by name and by IP.

## Root cause

**Confirmed:** the break was at or beyond Astracap's WAN interface. Restarting Astracap fixed it on 23 Dec. On 21–22 Dec it cleared by itself after 18 hours while Astracap stayed up.

**Likely cause (not proven, because the router's logs are gone):** the WAN hand-off between Astracap `Gi0/0` and the Xfinity gateway (`10.0.0.1`, in router mode, so the network is double-NATed) went stale. Astracap gets its WAN address by DHCP from that gateway. Three things fit both incidents:

- **A stale DHCP lease or ARP entry on either side.** The Xfinity gateway reboots or updates firmware (it does this overnight; 03:45 fits), or reassigns the `10.0.0.x` lease, and Astracap keeps using the old address or next hop. An Astracap reload forces a new DHCP DISCOVER and fresh ARP, which is consistent with "a reload fixed it in two minutes." A gateway-side reboot or lease renewal is consistent with "fixed itself at 03:45."
- **The Xfinity gateway blocking or rate-limiting the router** (xFi Advanced Security, device-block or connection-table limits). That also clears when the router reappears with a new session.
- **NAT or CPU state on Astracap.** Less likely, because the router's LAN-side BGP and DHCP stayed healthy through 18 hours. After the power cycle the NAT table peaks at 1,831 entries, CPU sits at 1% and about 185 MB of memory is free, so there is no sign of a capacity limit. State from before the power cycle is gone, so this can't be fully excluded.

### Router state after the power cycle

Read-only commands run on Astracap at 21:58 MST on 23 Dec:

- **Uptime was 2 h 14 m, and the reload reason was `power-on`.** It was a power cycle, so there is no crash record, and the log buffer from before 19:44 is gone.
- **The router clock is about 1 h 27 m fast and unsynced** (`*06:25 UTC` against a real 04:58 UTC; the `*` means it is not synced). Its log stamps line up with ace only after that correction: Gi0/0 up at router-time 04:11:46 is 19:44:20 MST, and BGP up at 04:12:01 matches BIRD's 19:44:23. **Router logs sent to ace would have wrong timestamps until NTP is set up** (step 1 below).
- **WAN:** Gi0/0 got `10.0.0.145/24` from `10.0.0.1` 12 seconds after link-up. The lease is **48 hours (renew at 24 h, rebind at 42 h)**, and the default route is static to `10.0.0.1`. A renewal the gateway answered badly, or a gateway reboot that handed out a new lease, would leave the router up with no working WAN. That fits the stale-lease theory, but the lease times from before the power cycle are gone, so it is still unproven. The gateway's own log would show it.
- **NAT:** PAT overload on Gi0/0, 150 active, 1,831 peak, zero misses. Healthy.
- **Side findings, which didn't cause the outage:**
  - BGP `MAXPFX`: the AbuseIPDB feed sends **9,001 prefixes against a 12,000 max-prefix limit**. If the feed grows past 12,000, the router may tear down the BGP session (depending on `warning-only`). That would drop the blackhole routes, not the internet.
  - DHCP ping conflicts for `192.168.5.22` and `.25`: devices with static addresses inside the DHCP pool. Exclude them from the pool.

**Ruled out:**

- **The switch (Astraquasar):** no link loss on ace's bond, and the switch stayed reachable.
- **The AbuseIPDB BGP blackhole:** the session stayed up through outage 1, the route count stayed at 10,000 (same as before), and the resolvers are allowlisted. It also fails open.
- **ace's conntrack:** peaked at 7.5k against a 262k limit, so it was a symptom, not the cause.
- **Technitium itself:** it answered the whole time. Its upstream was gone.

## Contributing factors

1. **No WAN or upstream monitoring.** Every probe checks LAN services. The DNS probe checks split-horizon internal names only. An 18-hour total internet outage raised no alert.
2. **ace's journal only holds about 1.5 days.** It contains nothing before 22 Dec 00:00. Kernel audit records (~226k lines/hour, about 5M/day) fill the 4 GB journald cap. Loki and Technitium's own logs had to stand in.
3. **The routers don't send syslog anywhere.** `/var/log/cisco-syslog/` on ace has been empty since June, and rsyslog is listening on UDP/514 unused. The Astracap reload wiped its in-memory log buffer, which held the real evidence.
4. **Double NAT through the Xfinity gateway.** This adds a second device with its own DHCP, NAT and firmware schedule that we neither monitor nor log.
5. **A single DNS server for all clients.** This is by design (see [dns-ace.md](dns-ace.md)) and didn't cause the outage, but it hides *why* things fail: clients see "no internet" whether the WAN is down or only DNS is.

## What we could not see

- Astracap: `show logging`, `show dhcp lease`, `show ip nat statistics`, `show interfaces Gi0/0` from **before** the power cycle. The log buffer was lost. The state afterwards is recorded above.
- The Xfinity gateway's event log (Troubleshooting → Logs on `http://10.0.0.1`, needs your admin login). **This is the single most useful thing to check now:** look for reboots, firmware updates or DHCP events at about 21 Dec 09:28, 22 Dec 03:45 and 23 Dec 18:50.

## Remediation

### Done on ace (this change)

| # | Change | Why |
|---|--------|-----|
| 1 | Blackbox ICMP probes to the Xfinity gateway (`10.0.0.1`) and the internet (`1.1.1.1`, `8.8.8.8`) | Detects WAN loss and shows *which hop* failed (gateway vs ISP) |
| 2 | A DNS recursion probe through Technitium for a public name | Catches upstream DNS failure, which the current probe misses |
| 3 | Grafana alerts `ace_wan_down` (1.1.1.1 and 8.8.8.8 both unpingable for 3 min), `ace_isp_gateway_down` (10.0.0.1 unpingable for 3 min) and `ace_upstream_dns_failing` (Technitium can't resolve a public name while the internet answers) | Alerts you. The email only goes out once the WAN is back, but you learn an outage happened and how long it lasted, instead of never. The existing `ace_external_probe_blind` runs on crux behind the same NAT, so by design it can't see this |
| 4 | journald: `SystemMaxUse=32G`, `MaxRetentionSec=30day` | Keeps about a week of journal despite the audit volume. Disk has 1.9 TB free |

### Owner steps on the router (I can't apply these)

1. **Send router and switch logs to ace**, so the next reload doesn't destroy the evidence:
   ```text
   configure terminal
    ntp server 192.168.5.5
    ! or a public pool, e.g. ntp server 0.pool.ntp.org, if ace isn't serving NTP
    clock timezone MST -7 0
    service timestamps log datetime localtime msec show-timezone
    logging buffered 64000 informational
    logging host 192.168.5.5
    logging trap informational
   end
   write memory
   ```
   (Same `logging host` on Astraquasar.)
2. **Auto-heal the WAN on Astracap** with IP SLA plus EEM. If both `1.1.1.1` and `8.8.8.8` are unreachable for 3 minutes, bounce `Gi0/0` (fresh DHCP and ARP, the same effect as tonight's reload without dropping the LAN) and log it:
   ```text
   ip sla 10
    icmp-echo 1.1.1.1 source-interface GigabitEthernet0/0
    frequency 30
   ip sla schedule 10 life forever start-time now
   ip sla 11
    icmp-echo 8.8.8.8 source-interface GigabitEthernet0/0
    frequency 30
   ip sla schedule 11 life forever start-time now
   track 10 ip sla 10 reachability
   track 11 ip sla 11 reachability
   track 12 list boolean or
    object 10
    object 11
    delay down 180 up 30
   event manager applet WAN-AUTOHEAL
    event track 12 state down
    action 1.0 syslog priority errors msg "WAN unreachable 3 min - bouncing Gi0/0"
    action 2.0 cli command "enable"
    action 3.0 cli command "show dhcp lease | append flash:wan-heal.log"
    action 4.0 cli command "configure terminal"
    action 5.0 cli command "interface GigabitEthernet0/0"
    action 6.0 cli command "shutdown"
    action 7.0 wait 5
    action 8.0 cli command "no shutdown"
    action 9.0 cli command "end"
   end
   write memory
   ```
3. **Next time, before rebooting anything**, capture this from `ssh astracap` (it takes 30 seconds and settles the root cause):
   `show logging`, `show dhcp lease`, `show ip interface brief`, `show ip route 0.0.0.0`, `ping 10.0.0.1`, `ping 1.1.1.1 source Gi0/0`, `show ip nat statistics`, `show processes cpu history`.
4. **Consider putting the Xfinity gateway in bridge mode** so Astracap gets the public IP directly. That removes the double NAT and the second DHCP/firmware layer that is the most likely culprit. Note that static NAT and the WAN-address logic in `coolify-edge-nat` and the AbuseIPDB allowlist would need checking afterwards.

## Update 2026-12-27: third outage and WAN link flaps

Read from ace's probes and read-only `show` commands on Astracap at 18:06 MST on 27 Dec. Router log times are corrected for its clock, which is still about 1 h 27 m fast (NTP is still off).

| Time (MST) | Event | Source |
|------------|-------|--------|
| 24 Dec 20:00 | `10.0.0.1`, `1.1.1.1` and `8.8.8.8` all stop answering together | `blackbox-wan` probes |
| 24 Dec 20:54–20:57 | Astracap is power-cycled and the internet returns | probe of `192.168.5.1:22`, `show version` (`power-on`) |
| 24 Dec 21:42, 22:17 | Gi0/0 (cable to the gateway) loses link for about 6 s | `show logging` |
| 25 Dec 01:30–01:36 | Gi0/0 loses link several times | `show logging`, probes |

- After the boot and after every flap that stayed up, the gateway handed Astracap **the same address, `10.0.0.145`**. On 27 Dec the lease was bound and renewing normally.
- In the 24 Dec outage the gateway itself was unreachable, so the break was between Astracap and the gateway, not at the ISP.
- A new *public* IP on the gateway does not change Astracap's `10.0.0.x` lease, and Astracap cannot see it. It does make public DNS stale: nothing on ace updates the `ip1.lc1.nm.us` A record.
- A stale lease is still unproven, because the power cycle cleared the router's state again. The flaps also fit a rebooting gateway or a bad cable or port.
- The owner steps under Remediation (syslog, NTP, auto-heal) had not been applied.
