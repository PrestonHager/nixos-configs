# Homebridge on ace

Implementation: `nixos/homebridge/default.nix` (`homelab.homebridge`) and `nixos/homebridge/sso.nix` (Keycloak login), built on the nixpkgs `services.homebridge` module (Homebridge 2.x and the config UI, run as one `homebridge.service`). Plugins live in `nixos/homebridge/plugins/`.

## Access (LAN only)

| What | Port | Reachable from |
|------|------|----------------|
| Web UI | `https://homebridge.prestonhager.com` (Caddy, Keycloak login) | `192.168.5.0/24` and ace only (403 elsewhere, tailnet and VPN included) |
| HomeKit (HAP) main bridge | TCP 51826 | `192.168.5.0/24` only |
| HAP child bridges | TCP 52100–52149 | `192.168.5.0/24` only |
| mDNS (discovery) | UDP 5353 | `192.168.5.0/24` only |
| Camera stream return (RTCP/audio) | UDP 10000–20000 | `192.168.5.0/24` only |

- The ports are opened by `iptables -s 192.168.5.0/24` rules, not by `allowedTCPPorts`, because those would open them on every interface, the tailnet included. IPv6 stays closed.
- HAP and mDNS are also bound to `bond0` (`bridge.bind`), so the bridge is not advertised on `tailscale0`, the podman bridges, or `virbr1`.
- The UI itself listens on `127.0.0.1:8581` only. Caddy is the only way in.
- `homebridge.prestonhager.com` resolves only in Technitium (LAN) and in ace's `/etc/hosts`. There is no public DNS record.
- The UI's web terminal is turned off (`HOMEBRIDGE_CONFIG_UI_TERMINAL=0`). The nixpkgs module turns it on, and it would give a shell as the `homebridge` user.
- Away from home, the Home app reaches the bridge through an Apple home hub (Apple TV or HomePod) on the LAN, not through ace.

## Login (Keycloak)

The config UI has no OIDC support, so the login happens in front of it:

1. Caddy (`homebridge.prestonhager.com`) refuses anything outside `192.168.5.0/24` and loopback.
2. `forward_auth` asks oauth2-proxy (`homebridge-oauth2-proxy.service`, `127.0.0.1:4182`). Without a session, it redirects to Keycloak.
3. oauth2-proxy lets in only members of the Keycloak group **`homebridge_admin`**. Add people to it in the Keycloak admin console (docs/keycloak-users.md).
4. The UI runs with `auth: none`, so everyone who gets through is a Homebridge admin.

| Setting | Value |
|---------|-------|
| Keycloak client | `homebridge` (`homelab.keycloak.clients.homebridge`), PKCE S256 |
| Redirect URI | `https://homebridge.prestonhager.com/oauth2/callback` |
| Secrets | `/var/lib/homebridge-oauth/oauth.env` (root 0600), generated on first start. `keycloak-realm-sync` sets the Keycloak client secret from it. Delete the file and rebuild to roll both secrets. |
| Session | cookie `_homebridge_oauth2`, 7 days |

To turn the login off, set `homelab.homebridge.sso.enable = false`. The UI then goes back to its own form login on `192.168.5.5:8581`, which is LAN-only.

**Pairing:** in the Home app, choose Add Accessory → More options, then pick "Ace Homebridge", or scan the QR code shown in the UI. The PIN is `196-01-350`. It only matters while the bridge is unpaired. Changing `bridge.username` or `bridge.pin` later means removing the bridge and adding it again.

## Plugins

`homelab.homebridge.plugins` is a list of Nix packages. Each one is an npm package built with `buildNpmPackage`, with its source and dependencies pinned by hash. On every start the service links each package into `/var/lib/homebridge/node_modules/<name>`, and it removes links left from earlier generations. To add a plugin:

1. Copy `nixos/homebridge/plugins/tuya-platform.nix`, and change the source and `passthru.homebridgePluginName` (the npm name).
2. Build with `hash`/`npmDepsHash` set to `lib.fakeHash`, then paste the hashes from the errors.
3. Add the package to `homelab.homebridge.plugins`, and add its platform or accessory to `services.homebridge.settings`.

If the plugin imports values from `homebridge` at runtime, link `homebridge` into the plugin's `node_modules`, as the Tuya package does.

Plugins currently packaged here:

- `nixos/homebridge/plugins/hubspace-platform.nix` (`homebridge-hubspace-platform`, 2.1.9) — Hubspace cloud outlets (`homelab.homebridge.hubspace.enable`). Credentials stay in `/var/lib/homebridge/config.json`.
- `nixos/homebridge/plugins/tuya-platform.nix` (`@0x5e/homebridge-tuya-platform`, 1.7.0-beta.58) — Tuya cloud pet feeder/camera (`homelab.homebridge.tuya.enable`).

Plugins installed from the UI still work, but they are not managed here. The UI cannot update a Nix-built plugin, because the plugin lives in the read-only Nix store. Bump the version in the `.nix` file instead.

Settings set in Nix (`services.homebridge.settings`) are merged into `config.json` on every start. Changes made in the UI to other fields are kept.

## Tuya pet feeder

Plugin: [`@0x5e/homebridge-tuya-platform`](https://github.com/0x5e/homebridge-tuya-platform), pinned at 1.7.0-beta.58. It is the maintained fork of Tuya's official plugin. It supports pet feeders (Tuya category `cwwsq`, which shows as a switch that triggers a feed) and cameras (`sp`, live video in the Home app).

Other plugins that were looked at and rejected:

- `tuya/tuya-homebridge`: stopped at 1.5.0 in 2023, and has no feeder support.
- `gokselb/tuya-homebridge-pet-feeder`: an unmodified copy of `tuya/tuya-homebridge` 1.5.0, with no feeder code at all.
- `homebridge-tuya-local`: LAN-only, but its device types cannot send the integer `manual_feed` data point, and it has no camera support.

### Setup (one time)

1. On [iot.tuya.com](https://iot.tuya.com), create a Cloud project with the "Smart Home" development method, in the data center your Smart Life account uses (Western America for the US). Then link the Smart Life app account under Devices → Link App Account.
2. Make sure the project has these API products: Authorization, Smart Home Devices Management, Smart Home Family Management, Smart Home Scene Linkage, Smart Home Data Service, Device Status Notification, and IoT Video Live Stream (for the camera).
3. Add the credentials to nix-secrets as `secrets/homebridge.yaml`, under the key `tuya-options`. The value is a JSON object, which is merged into the platform's `options`:

   ```yaml
   tuya-options: '{"endpoint":"https://openapi.tuyaus.com","accessId":"...","accessKey":"...","countryCode":1,"username":"you@example.com","password":"..."}'
   ```

4. Set `homelab.homebridge.tuya.secretConfigured = true` in `hosts/ace/default.nix`, update the `nix-secrets` input, and rebuild.

The credentials are written to `/var/lib/homebridge/config.json` (mode 0600, `homebridge` user). Anyone in `homebridge_admin` can see them in the UI config editor.

### What goes to Tuya

- **ace to Tuya:** this plugin works only through the Tuya cloud. It logs in with the Smart Life account, sends commands over HTTPS (OpenAPI), and receives status over MQTT. For the camera, it asks Tuya for an RTSP URL on Tuya's media servers, and ffmpeg pulls the video from there and forwards it to the Home app.
- **Feeder to Tuya:** the feeder keeps its own cloud connection whatever runs on ace. ace cannot stop it, because the feeder's traffic does not pass through ace.
- **Home app to ace:** stays on the LAN, end-to-end encrypted (HAP). Nothing about HomeKit goes to Tuya.

A local-only setup (no Tuya cloud) would need three things:

1. The feeder's `localKey`. Getting it takes one fetch from the Tuya cloud (for example with `tinytuya wizard`).
2. A small custom plugin that sends the feeder's data points over the Tuya LAN protocol. No maintained plugin handles feeders.
3. A rule on Astracap (an ACL on the feeder's DHCP reservation) that blocks the feeder from the internet.

Tuya cameras stream through Tuya's cloud or P2P, so live video would most likely stop working. Feeding schedules are stored on the feeder, so they usually keep running.

## Operations

```bash
systemctl status homebridge
journalctl -u homebridge -f
ls -la /var/lib/homebridge/node_modules/@0x5e/
```

The state in `/var/lib/homebridge` (pairings, cached accessories, `config.json`) is in the nightly restic backup (`nixos/backup.nix`), except `node_modules`. If the pairing data is lost, the bridge has to be paired again.

**mDNS and Technitium:** Technitium's loopback DNS port moved from 5353 to 5335 for this. Podman held `127.0.0.1:5353/udp`, so any mDNS responder on ace failed with `EADDRINUSE`.
