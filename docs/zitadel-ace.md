# Zitadel (retired)

Zitadel used to be ace's identity provider for the web apps (Grafana, Nextcloud, Jellyfin, Coolify, Hydrodactyl and others). It ran as a Podman pod with the Zitadel API, the login UI v2 and its own Postgres (`zitadel-db`), behind Caddy at https://zitadel.prestonhager.com.

Every app has since been moved to Keycloak (realm `homelab`, see [keycloak-ace.md](./keycloak-ace.md)), and Zitadel has been removed from the config. There is no Zitadel container or vhost any more, and the Technitium `zitadel` record is no longer declared.

## What was removed

- `nixos/containers/zitadel.nix` (the pod) and `nixos/caddy/zitadel.nix` (vhost `zitadel.prestonhager.com`).
- `nixos/auth/default.nix`: the `services.zitadel-sso` option and `/etc/zitadel-sso/endpoints.json`.
- `scripts/zitadel-homelab-groups-action.js` and the one-off `scripts/technitium-sso-relink.sh`.
- The `zitadel-db` Postgres dump and `/zitadel/login-client` from backups (`nixos/backup.nix`).
- The Zitadel Prometheus, blackbox and external probe targets, and the LAN DNS checks for it.
- The Technitium `zitadel` record.
- Zitadel version tracking (`ace-version-check.sh`, `ace-service-update-registry.json` and the version alert regex).
- The `useKeycloak` toggles in `grafana.nix`, `wg-portal.nix` and `technitium-sso.nix` (these are Keycloak-only now).
- The Zitadel-to-Keycloak migration code in Hydrodactyl, Pterodactyl, Coolify and Nextcloud.

## Leftovers

Some data, records and secrets from the Zitadel era may still exist, for example `/zitadel` on ace, the public Cloudflare CNAME and the LAN Technitium record for `zitadel.prestonhager.com` (the zone sync never deletes records), `secrets/containers/zitadel-config.yaml` in nixos-secrets, and Zitadel-era values still inside some sops env files. Nothing in the config reads them any more.
