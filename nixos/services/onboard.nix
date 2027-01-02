# LAN/VPN-only one-step user onboarding GUI (onboard.prestonhager.com).
# Source: apps/onboard/ (stdlib Python 3 + static HTML/CSS/JS).
#
# Creates Keycloak users, sends execute-actions invite emails (or one-time
# temporary passwords), assigns groups, and immediately provisions Coolify
# users + project-scoped RBAC grants (team_user.access). Requires Keycloak
# OIDC login (PKCE S256) as a member of the `admin` group.
#
# Client and session secrets are generated once on ace in
# /var/lib/homelab-onboard/oidc.env (0600, root-only), never committed to git
# or placed in the Nix store.
{ config, lib, pkgs, homepageSite, ... }:

let
  appDir = ../../apps/onboard;
  dataDir = "/var/lib/homelab-onboard";
  oidcEnv = "${dataDir}/oidc.env";
  port = 8095;
  domain = "onboard.prestonhager.com";
  kc = import ../auth/keycloak-lib.nix;
in
{
  homelab.keycloak.clients.onboard = {
    name = "Member Onboarding";
    baseUrl = "https://${domain}";
    consoleGroups = [ "admin" ];
    redirectUris = [ "https://${domain}/auth/callback" ];
    postLogoutRedirectUris = [ "https://${domain}/" ];
    webOrigins = [ "https://${domain}" ];
    secret = {
      file = oidcEnv;
      key = "OIDC_CLIENT_SECRET";
    };
    settings.attributes."pkce.code.challenge.method" = "S256";
  };

  systemd.tmpfiles.rules = [
    "d ${dataDir} 0700 root root -"
  ];

  systemd.services.onboard-oidc-env = {
    description = "Ensure OIDC and session secrets exist for homelab-onboard";
    before = [ "keycloak-realm-sync.service" "homelab-onboard.service" ];
    wantedBy = [ "multi-user.target" ];
    serviceConfig = {
      Type = "oneshot";
      RemainAfterExit = true;
      UMask = "0077";
    };
    script = ''
      set -euo pipefail
      install -d -m 0700 ${dataDir}
      if [ ! -s ${oidcEnv} ]; then
        client_secret=$(${pkgs.openssl}/bin/openssl rand -hex 32)
        session_secret=$(${pkgs.openssl}/bin/openssl rand -hex 32)
        printf 'OIDC_CLIENT_SECRET=%s\nSESSION_SECRET=%s\n' "$client_secret" "$session_secret" > ${oidcEnv}.tmp
        chmod 600 ${oidcEnv}.tmp
        mv -f ${oidcEnv}.tmp ${oidcEnv}
      fi
    '';
  };

  systemd.services.keycloak-realm-sync = {
    wants = [ "onboard-oidc-env.service" ];
    after = [ "onboard-oidc-env.service" ];
  };

  systemd.services.homelab-onboard = {
    description = "LAN/VPN-only one-step user onboarding GUI";
    after = [ "network-online.target" "sops-nix.service" "onboard-oidc-env.service" "keycloak-realm-sync.service" "podman-keycloak.service" "podman-coolify-db.service" "podman-wg-portal.service" "caddy.service" ];
    wants = [ "network-online.target" "podman-keycloak.service" "podman-coolify-db.service" "podman-wg-portal.service" ];
    wantedBy = [ "multi-user.target" ];
    environment = {
      ONBOARD_HOST = "127.0.0.1";
      ONBOARD_PORT = toString port;
      ONBOARD_PUBLIC_URL = "https://${domain}";
      KEYCLOAK_URL = "https://${kc.domain}";
      KEYCLOAK_REALM = kc.realm;
      KEYCLOAK_CONFIG_ENV = config.sops.secrets."keycloak-config-env".path;
      ONBOARD_OIDC_ENV = oidcEnv;
      ONBOARD_CLIENT_ID = "onboard";
      ONBOARD_REQUIRED_GROUP = "admin";
      ONBOARD_DATA_DIR = dataDir;
      PODMAN_BIN = "${pkgs.podman}/bin/podman";
      WG_PORTAL_URL = "https://wg.prestonhager.com";
      WG_PORTAL_CONFIG = "/run/wg-portal/config.yaml";
      WG_INTERFACE = "wg0";
      SMTP_ENV_FILE = config.sops.secrets."nextcloud-environment".path;
      SMTP_FROM = "WireGuard Portal <admin@prestonhager.com>";
      HOMEPAGE_ASSETS_DIR = "${homepageSite}/assets";
      SEVENZIP_BIN = "${pkgs._7zz}/bin/7zz";
      GPG_BIN = "${pkgs.gnupg}/bin/gpg";
    };
    serviceConfig = {
      ExecStart = "${pkgs.python3}/bin/python3 ${appDir}/server.py";
      Restart = "on-failure";
      RestartSec = 5;
      NoNewPrivileges = true;
      ProtectHome = true;
      PrivateTmp = true;
      ProtectKernelModules = true;
      ProtectKernelLogs = true;
      ProtectClock = true;
      RestrictRealtime = true;
      RestrictAddressFamilies = [ "AF_UNIX" "AF_INET" "AF_INET6" "AF_NETLINK" ];
    };
  };
}
