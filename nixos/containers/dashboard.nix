# Homelab dashboard (dash.prestonhager.com, LAN only). Source and design:
# github.com/PrestonHager/homelab-dashboard (private). ace builds the image
# from the flake input; it's never pushed to a registry.
#
# Login is OIDC inside the app against the Keycloak `homelab` realm, client
# `dashboard`, and only members of `dashboard_admin` get in.
{ config, pkgs, inputs, ... }:

let
  sops-path = builtins.toString inputs.nix-secrets;
  image = inputs.homelab-dashboard.packages.${pkgs.stdenv.hostPlatform.system}.image;
  port = 8092;
  # Layouts and settings, in SQLite. nixos/backup.nix copies it nightly.
  dataDir = "/var/lib/homelab-dashboard";
in
{
  homelab.keycloak.clients.dashboard = {
    name = "Homelab Dashboard";
    baseUrl = "https://dash.prestonhager.com";
    consoleGroups = [ "dashboard_admin" ];
    redirectUris = [ "https://dash.prestonhager.com/auth/callback" ];
    postLogoutRedirectUris = [ "https://dash.prestonhager.com/" ];
    secret = {
      file = config.sops.secrets."dashboard-env".path;
      key = "OIDC_CLIENT_SECRET";
    };
    settings.attributes."pkce.code.challenge.method" = "S256";
  };
  homelab.keycloak.groups = [ "dashboard_admin" ];
  homelab.keycloak.testUser.groups = [ "dashboard_admin" ];

  sops.secrets."dashboard-env" = {
    # OIDC_CLIENT_SECRET, SESSION_SECRET (at least 32 characters), JEV_API_KEY,
    # and CLAUDE_CODE_OAUTH_TOKEN from `claude setup-token` for level 1 answers.
    sopsFile = "${sops-path}/secrets/containers/dashboard.yaml";
    key = "dashboard-env";
    restartUnits = [ "podman-dashboard.service" "keycloak-realm-sync.service" ];
  };

  # The app runs as nobody (65534) inside the container.
  systemd.tmpfiles.rules = [ "d ${dataDir} 0700 65534 65534 -" ];

  virtualisation.oci-containers.containers.dashboard = {
    autoStart = true;
    imageFile = image;
    image = "homelab-dashboard:latest";
    ports = [ "127.0.0.1:${toString port}:3000" ];
    volumes = [ "${dataDir}:/data" ];
    environmentFiles = [
      config.sops.secrets."dashboard-env".path
      # MCP_SERVERS for level 1 answers (nixos/mcp.nix).
      config.sops.templates."dashboard-mcp.env".path
    ];
    environment = {
      PUBLIC_URL = "https://dash.prestonhager.com";
      OIDC_ISSUER = "https://keycloak.prestonhager.com/realms/homelab";
      OIDC_CLIENT_ID = "dashboard";
      REQUIRED_GROUP = "dashboard_admin";
      # Prometheus publishes on the podman0 gateway (nixos/containers/prometheus.nix).
      PROMETHEUS_URL = "http://10.88.0.1:9090";
      GRAFANA_URL = "https://grafana.prestonhager.com";
    };
    extraOptions = [
      # Reach Keycloak through Caddy on the podman0 gateway, like grafana-pod.
      # Caddy lets the podman bridge use only the OIDC back-channel paths.
      "--add-host=keycloak.prestonhager.com:10.88.0.1"
      # The MCP servers, through Caddy, which lets the podman bridge in with a token.
      "--add-host=mcp.prestonhager.com:10.88.0.1"
      "--dns=192.168.5.5"
      # Each level 1 answer runs a Claude Code process, which needs room.
      "--memory=1g"
      "--read-only"
      # Claude Code writes scratch files to /tmp. Its config lives in /data/claude.
      "--tmpfs=/tmp:rw,size=64m,mode=1777"
      "--cap-drop=ALL"
      "--security-opt=no-new-privileges"
    ];
  };

  # Recreate the container when a new image is built.
  systemd.services.podman-dashboard.restartTriggers = [ image ];
}
