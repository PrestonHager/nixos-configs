# ph-nixos

Personal laptop/desktop NixOS configuration (MSI Summit E16 Flip).

| Field | Value |
|-------|-------|
| Hostname | `ph-nixos` |
| Flake | `nixos-rebuild switch --flake /etc/nixos#ph-nixos` |
| Desktop | GNOME (`nixos/gnome/`) |
| User | `prestonh` via home-manager |

## Imports

`hosts/ph-nixos/default.nix` pulls in the shared `nixos/` base, GNOME desktop stack, YubiKey support, and `users/prestonh` home-manager config (Neovim, Bitwarden CLI, SSH aliases for Astracap/Astraquasar, etc.).

Unlike ace and the Wings nodes, **ph-nixos does not run homelab services** — it is a client machine that uses LAN DNS (192.168.5.5), Vaultwarden SSH keys, and SSH to ace/crux/nova.

## Rebuild

```bash
sudo nixos-rebuild switch --flake /etc/nixos#ph-nixos
```

See **Shared → Network & SSH / Bitwarden** for Cisco device access and `bw ssh-agent` workflow.

## Latest review (2027-01-01)

- **Fixed in `/etc/nixos`:** `nix eval .#nixosConfigurations.ph-nixos` initially failed because `services.yubikey-agent.enable` (`nixos/yubikey.nix`) conflicted with GNOME's `services.gnome.gcr-ssh-agent.enable` on nixpkgs `c4761e9`. Disabled `gcr-ssh-agent` in `nixos/yubikey.nix`; both `ph-nixos` and `ph-nixos-wsl` now evaluate cleanly (`27.05.20261228.c4761e9`).
- See [Network & Fleet Review (2027-01-01)](../shared/network-review-2027-01-01.md) and [`/etc/nixos` & Ace Review (2027-01-01)](../ace/review-2027-01-01.md).
