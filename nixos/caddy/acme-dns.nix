# Cloudflare DNS-01 for Caddy TLS — auto-issue certs without per-hostname Cloudflare edits.
# Enable after adding CLOUDFLARE_API_TOKEN to nix-secrets (see docs/dns-ace.md).
{ config, pkgs, lib, inputs, ... }:

let
  sops-path = builtins.toString inputs.nix-secrets;
  cfg = config.homelab.caddy.cloudflareAcme;
in {
  options.homelab.caddy.cloudflareAcme = {
    enable = lib.mkEnableOption ''
      Obtain Let's Encrypt certificates via Cloudflare DNS-01 challenge.
      Requires a scoped API token in nix-secrets. Set tls_resolvers to public
      DNS so propagation checks bypass Technitium split-horizon (see docs/dns-ace.md).
    '';

    accountId = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      example = "12f5428fd594b9e9c2eaadfdd0fdc857";
      description = ''
        Cloudflare account id (not secret). Not used by caddy-dns/cloudflare for
        DNS-01; stored for scripts/docs. Set via homelab.caddy.cloudflareAcme.accountId.
      '';
    };

    package = lib.mkOption {
      type = lib.types.package;
      default =
        let
          base = pkgs.caddy.withPlugins {
            # v0.2.3 + postPatch: accept cfat_/cfut_ tokens (>50 chars); upstream #123.
            plugins = [ "github.com/caddy-dns/cloudflare@v0.2.3" ];
            # The old hash (sha256-9tO1blZoDhfxBbHMYsJzEWejuAuzM36/56dBR68dVKk=)
            # never matched the real upstream vendor tree; builds only succeeded
            # while a stale copy sat in the store. Re-fetching fails loudly with
            # "hash mismatch". The vendor tree changes whenever nixpkgs moves Caddy.
            # Current value (Caddy 2.11.7, nixpkgs 2026-10-23): confirmed by two
            # independent fetches agreeing; the tree checks out as
            # caddy-dns/cloudflare v0.2.3 with the {35,50} token regexp the
            # postPatch below rewrites.
            hash = "sha256-asVtRI1AzCslxdtVIX6jOwGi38nvroDKNe3x69lg6vM=";
          };
        in
        base.overrideAttrs (old: {
          postPatch = (old.postPatch or "") + ''
            sed -i 's/{35,50}/{35,256}/' vendor/github.com/caddy-dns/cloudflare/cloudflare.go
          '';
        });
      description = "Caddy binary with github.com/caddy-dns/cloudflare plugin.";
    };
  };

  config = lib.mkIf cfg.enable {
    sops.secrets."cloudflare-acme-env" = {
      sopsFile = "${sops-path}/secrets/cloudflare.yaml";
      key = "acme-env";
      mode = "0400";
    };

    services.caddy = {
      package = cfg.package;
      # Keep dns cloudflare scoped to ace's own Cloudflare-managed vhosts
      # (not globalConfig) so the catch-all "https://" site in caddy/coolify.nix
      # can issue on-demand HTTP-01 certs for arbitrary external Coolify domains
      # without hitting a Caddy automation-policy conflict.
      virtualHosts = let
        cloudflareHosts = [
          "*.apps.prestonhager.com"
          "cloud.prestonhager.com"
          "coolify.prestonhager.com"
          "crux.lc1.nm.us.prestonhager.com"
          "dash.prestonhager.com"
          "dns.prestonhager.com"
          "elara.lc1.nm.us.prestonhager.com"
          "grafana.prestonhager.com"
          "homebridge.prestonhager.com"
          "homelab.prestonhager.com"
          "jellyfin.prestonhager.com"
          "keycloak.prestonhager.com"
          "loftiawiki.com"
          "loftiawiki.org"
          "matrix.prestonhager.com"
          "mcp.prestonhager.com"
          "metrics.wg.prestonhager.com"
          "onboard.prestonhager.com"
          "panel.prestonhager.com"
          "prometheus.prestonhager.com"
          "serverdocs.prestonhager.com"
          "test.panel.prestonhager.com"
          "update.prestonhager.com"
          "vault.prestonhager.com"
          "wg.prestonhager.com"
        ];
        cfTls = lib.mkBefore ''
          tls {
            dns cloudflare {env.CLOUDFLARE_API_TOKEN}
            resolvers 1.1.1.1 8.8.8.8
          }
        '';
      in
      lib.genAttrs cloudflareHosts (_: { extraConfig = cfTls; });
    };

    systemd.services.caddy.serviceConfig = {
      EnvironmentFile = lib.mkAfter [ config.sops.secrets."cloudflare-acme-env".path ];
    };
  };
}
