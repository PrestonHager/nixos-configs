# Local /etc/hosts entries for services terminated by Caddy on this host (ace).
# Lets on-box tools (curl, health checks, CLI) resolve *.prestonhager.com to loopback
# instead of timing out on public DNS / hairpin NAT.
#
# Install:
#   bash ~/nixos/apply-local-hosts.sh
#   sudo nixos-rebuild switch --flake /etc/nixos#ace

{ config, lib, ... }:

{
  networking.hosts."127.0.0.1" = [
    # Pterodactyl
    "panel.prestonhager.com"
    "test.panel.prestonhager.com"

    # Monitoring & media
    "update.prestonhager.com"
    "grafana.prestonhager.com"
    "prometheus.prestonhager.com"
    "jellyfin.prestonhager.com"
    "cloud.prestonhager.com"

    # Identity / infra
    "vault.prestonhager.com"
    "wg.prestonhager.com"
    "metrics.wg.prestonhager.com"
    "dns.prestonhager.com"
    "zitadel.prestonhager.com"
    "keycloak.prestonhager.com"
    "git.prestonhager.com"

    # Matrix / wiki / docs / other Caddy vhosts on ace
    "serverdocs.prestonhager.com"
    "dash.prestonhager.com"
    "mcp.prestonhager.com"
    "homebridge.prestonhager.com"
    "homelab.prestonhager.com"
    "matrix.prestonhager.com"
    "spacetime.prestonhager.com"
    # K80 AI stack — docs/ace-k80-gpu.md (TEMPORARILY DISABLED with OpenClaw)
    # "ai.prestonhager.com"
    "test.sui.prestonhager.com"
    "faucet.test.sui.prestonhager.com"
    "indexer.test.sui.prestonhager.com"
    # Coolify dashboard (nixos/caddy/coolify.nix)
    "coolify.prestonhager.com"

    "loftiawiki.org"
    "loftiawiki.com"
  ]
  # Staging vhost exists only with homelab.mediawiki.enableUpgrade
  # (nixos/containers/mediawiki.nix); "or false" for hosts without that module.
  ++ lib.optional (config.homelab.mediawiki.enableUpgrade or false) "upgrade.loftiawiki.org";

  networking.hosts."192.168.5.5" = [ "ace.internal.prestonhager.com" ];
  networking.hosts."192.168.5.6" = [ "crux.internal.prestonhager.com" ];
  networking.hosts."192.168.5.7" = [ "nova.internal.prestonhager.com" ];
}
