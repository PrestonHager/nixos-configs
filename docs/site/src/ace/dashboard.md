# Homelab Dashboard

The homelab dashboard lives at https://dash.prestonhager.com.
It's LAN, tailnet and WireGuard only, behind the shared `lanOnly` guard.

The code and design live in the private repo `PrestonHager/homelab-dashboard`.
It has a widget grid you can add to, drag and resize.
The Service health widget shows every blackbox probe, its uptime and a history strip, and links each one to Grafana.

## How it's deployed

- The repo is a flake input, `homelab-dashboard`, fetched over `git+ssh` like `nix-secrets`.
- ace builds the image from source with `dockerTools.buildLayeredImage`, nothing is pushed to a registry.
- `virtualisation.oci-containers.containers.dashboard` loads it and runs it on `127.0.0.1:8092`.
- Caddy proxies `dash.prestonhager.com` to it (`nixos/caddy/dashboard.nix`).
- Technitium has a `dash` record and `/etc/hosts` maps it to loopback.
- Blackbox probes `https://dash.prestonhager.com/healthz` as an essential target.

The container runs read-only, as `nobody`, with all capabilities dropped and 1 GB of memory, since each level 1 answer runs a Claude Code process.
Claude Code (from nixpkgs) keeps its config in `/data/claude` and scratch files on a small `/tmp` tmpfs.

## Metrics

The app reads Prometheus at `http://10.88.0.1:9090`, the same podman0 address Grafana uses.
The browser never talks to Prometheus, it only calls the app's `/api/services`.

## Data

Layouts and settings live in SQLite at `/var/lib/homelab-dashboard/dashboard.sqlite`, mounted at `/data` in the container.
Every layout change is a new row, and the app keeps the last 500 for undo.

`homelab-db-dumps` takes a consistent copy each night as `/stor/backup/dumps/homelab-dashboard.sqlite`, and restic snapshots it with the other dumps.
To restore, stop `podman-dashboard`, copy the dump back owned by `65534`, and delete any `-wal` and `-shm` files next to it.

To pick up a new version of the app, bump the input and switch:

```sh
cd /etc/nixos
nix flake update homelab-dashboard
nixos-rebuild switch --flake /etc/nixos#ace
```

## Login

Login is OIDC inside the app against the Keycloak `homelab` realm.

- Client: `dashboard`, confidential, PKCE S256.
- Redirect: `https://dash.prestonhager.com/auth/callback`.
- Group: only members of `dashboard_admin` get in, everyone else sees a denied page.
- Sessions are signed cookies that last 12 hours.

The container reaches Keycloak through Caddy on the podman0 gateway (`10.88.0.1`), using the back-channel carve-out in `nixos/caddy/keycloak.nix`.

Test it with:

```sh
sudo bash tests/sso/run.sh dashboard
```

## Secrets

`secrets/containers/dashboard.yaml` in `nix-secrets`, key `dashboard-env`, as an env file:

- `OIDC_CLIENT_SECRET`: the Keycloak client secret. `keycloak-realm-sync` pushes it to Keycloak.
- `SESSION_SECRET`: signs the session cookies, at least 32 characters. Changing it logs everyone out.
- `JEV_API_KEY`: the TypeSafe Jev key the ask box routes questions with.
- `CLAUDE_CODE_OAUTH_TOKEN`: answers level 1 questions on Preston's Claude subscription. Make it on a PC with `claude setup-token`. Without it, the answer dialog says it isn't set.

Make a new session secret with `openssl rand -base64 48`.
