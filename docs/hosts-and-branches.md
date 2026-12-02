# One repo, many hosts

Every NixOS machine on the network builds from this repository. The machines differ only in which flake target they build: `nixos-rebuild switch --flake /etc/nixos#<host>`.

## Branches

| Branch | Purpose |
|--------|---------|
| `main` | The only long-lived branch. Every host's `/etc/nixos` checkout tracks `origin/main`. |
| feature branches | Short-lived. Open a pull request into `main`, merge, delete the branch. |

`dell-poweredge-r730xd` (ace's old working branch) and `wsl-nixos` (the WSL host) have both been merged into `main`. Do not start new work on them.

The git-drift check (`nixos/security/git-drift.nix`) compares each host's checkout with `origin/main` (`homelab.security.gitDrift.branch`). A host on another branch, or with local commits that are not on `origin/main`, shows up as drift in Grafana.

The automated updaters on ace (`ace-service-update-bump.sh` and `ace-nixpkgs-update.sh`) commit and run `git push origin HEAD`. With ace on `main`, they push straight to `main`.

## Flake targets

| Target | Machine | Hardware module | Notes |
|--------|---------|-----------------|-------|
| `#ace` | PowerEdge R730xd, 192.168.5.5 | `hardware/dell-poweredge-730xd` | Main server |
| `#mars` | PowerEdge R410, 192.168.5.15 | `hosts/mars/hardware.nix` + disko | Coolify deploy/build server |
| `#crux` | OptiPlex 7050, 192.168.5.6 | `hardware/dell-optiplex-7050` | Wings node + Coolify deploy server |
| `#nova` | OptiPlex 7050, 192.168.5.7 | `hardware/dell-optiplex-7050` | Wings node, disconnected (template) |
| `#elara` | OptiPlex, 192.168.5.8 | `hosts/elara/hardware.nix` + disko | Wings node |
| `#zenith` | OptiPlex, 192.168.5.9 | none yet | Planned. Does not evaluate until it has a hardware config. |
| `#ph-nixos` | MSI Summit E16 Flip (native) | `hardware/msi-summit-e16flip` | GNOME laptop |
| `#ph-nixos-wsl` | MSI Summit E16 Flip (NixOS-WSL) | `hardware/msi-summit-e16flip-wsl` | WSL, uses the Windows SSH agent |

The Wings nodes share `hosts/pterodactyl-nodes/`; the flake adds `hosts/<name>/default.nix` on top when it exists. Every other host has its own `hosts/<name>/default.nix`, which imports the shared `nixos/` base plus whatever that machine needs.

## Moving an existing host onto `main`

On a host whose checkout is still on an old branch:

```bash
cd /etc/nixos
sudo git status                # must be clean; commit or stash anything local first
sudo git fetch origin
sudo git checkout main
sudo git reset --hard origin/main
sudo nixos-rebuild switch --flake /etc/nixos#<host>
```

Then delete the old local branch (`sudo git branch -d dell-poweredge-r730xd`).

## Adding a new host

1. Install NixOS, then clone the repo into `/etc/nixos`:

   ```bash
   sudo git clone git@github.com:PrestonHager/nixos-configs.git /etc/nixos
   ```

2. Generate the hardware config and commit it under `hardware/<machine>/hardware-configuration.nix` (or `hosts/<name>/hardware.nix` for a one-off machine).
3. Create `hosts/<name>/default.nix` that sets `networking.hostName` and imports `../../nixos`, the hardware module and the users it needs.
4. Add the host to `nixosConfigurations` in `flake.nix` (or to the `nodes` set if it is a Wings node).
5. If the host needs secrets, add its age key (`ssh-to-age < /etc/ssh/ssh_host_ed25519_key.pub`) to `.sops.yaml` in `nixos-secrets` and run `sops updatekeys` on the files it needs ([Rotating secrets](./secret-rotation.md)).
6. Check that every host still evaluates, then open a PR into `main`:

   ```bash
   for h in $(nix eval --json .#nixosConfigurations --apply builtins.attrNames | tr -d '[]"' | tr , ' '); do
     echo "$h: $(nix eval --raw .#nixosConfigurations.$h.config.system.build.toplevel.drvPath 2>&1 | tail -1)"
   done
   ```

7. After the merge, on the new host: `sudo nixos-rebuild switch --flake /etc/nixos#<name>`.
