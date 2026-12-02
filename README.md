# nixos-configs

NixOS configurations for every machine on the homelab network, in one flake.
Each machine clones this repo into `/etc/nixos`, tracks `main`, and builds its
own flake target:

```sh
sudo nixos-rebuild switch --flake /etc/nixos#<host>
```

## Hosts

| Target | Machine | Role |
|--------|---------|------|
| `ace` | Dell PowerEdge R730xd (192.168.5.5) | Main server: Caddy, Podman services, DNS, monitoring, Keycloak SSO |
| `mars` | Dell PowerEdge R410 (192.168.5.15) | Coolify deploy/build server |
| `crux` | Dell OptiPlex 7050 (192.168.5.6) | Pterodactyl Wings node and Coolify deploy server |
| `nova` | Dell OptiPlex 7050 (192.168.5.7) | Wings node (disconnected, kept as a template) |
| `elara` | Dell OptiPlex (192.168.5.8) | Wings node |
| `zenith` | Dell OptiPlex (192.168.5.9) | Planned Wings node; needs a hardware config before it evaluates |
| `ph-nixos` | MSI Summit E16 Flip | GNOME laptop |
| `ph-nixos-wsl` | MSI Summit E16 Flip, NixOS-WSL | WSL development environment |

## Layout

| Path | Contents |
|------|----------|
| `flake.nix` | Inputs and one `nixosConfigurations.<host>` per machine |
| `hosts/<host>/` | Per-host entry point: hostname, imports, host-only settings |
| `hosts/pterodactyl-nodes/` | Shared config for the Wings nodes (crux, nova, elara, zenith) |
| `hardware/<machine>/` | Generated hardware configs shared by identical machines |
| `nixos/` | Shared modules: base system, Caddy, containers, monitoring, security, desktop |
| `users/` | home-manager configs (`users/prestonh`) |
| `modules/`, `plugins/`, `apps/` | Custom NixOS modules, panel plugins, and apps built by the flake |
| `docs/` | Runbooks, published as the mdBook site below |
| `tests/` | NixOS VM and SSO tests |

Secrets live in the private `nixos-secrets` repo (flake input `nix-secrets`)
and are decrypted with sops-nix.

## Branches

`main` is the only long-lived branch, and every host tracks it. Make changes on
a short-lived branch and open a pull request into `main`. The old per-machine
branches (`dell-poweredge-r730xd`, `wsl-nixos`) have been merged and are no
longer used.

See [docs/hosts-and-branches.md](docs/hosts-and-branches.md) for moving an
existing host onto `main` and for adding a new host.

## Setting up a host

```sh
sudo git clone git@github.com:PrestonHager/nixos-configs.git /etc/nixos
cd /etc/nixos
sudo nixos-rebuild switch --flake /etc/nixos#<host>
```

For a machine that has no target yet, generate its hardware config with
`nixos-generate-config`, add `hosts/<host>/default.nix` and a
`nixosConfigurations` entry in `flake.nix`, then follow the steps in
[docs/hosts-and-branches.md](docs/hosts-and-branches.md#adding-a-new-host).

Before opening a PR, check that every host still evaluates:

```sh
for h in $(nix eval --json .#nixosConfigurations --apply builtins.attrNames | tr -d '[]"' | tr , ' '); do
  echo "$h: $(nix eval --raw .#nixosConfigurations.$h.config.system.build.toplevel.drvPath 2>&1 | tail -1)"
done
```

## Documentation

Homelab runbooks are published as an mdBook site:

| Build | Command |
|-------|---------|
| Static HTML | `nix build .#docs` |
| Live preview | `nix develop .#docs-dev -c mdbook serve docs/site` |
| On ace (LAN) | https://serverdocs.prestonhager.com |

Source: `docs/*.md` (canonical) + `docs/site/` (mdBook wrapper). See
`docs/site/src/shared/local-development.md`.

Optional services (not enabled on hosts until you opt in):

- [GitHub Actions self-hosted runners](docs/github-runner.md) — `nixos/services/github-runner.nix`

## License

GPL-3.0, see [LICENSE](LICENSE).
