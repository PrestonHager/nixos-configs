# Homelab App Launcher served at https://keycloak.prestonhager.com/ (LAN/VPN only).
# Shows each signed-in user only the apps whose Keycloak groups they belong to.
# Admins (`admin` group) also get links to Keycloak Admin (/admin/) and
# Member Onboarding (onboard.prestonhager.com).
#
# Secrets are generated once on ace in /var/lib/homelab-launcher/oidc.env (0600).
{ config, lib, pkgs, homepageSite, ... }:

let
  appDir = ../../apps/launcher;
  dataDir = "/var/lib/homelab-launcher";
  oidcEnv = "${dataDir}/oidc.env";
  port = 8097;
  kc = import ../auth/keycloak-lib.nix;
in
{
  homelab.keycloak.clients.launcher = {
    name = "App Launcher";
    baseUrl = "https://${kc.domain}/";
    alwaysDisplayInConsole = true;
    redirectUris = [ "https://${kc.domain}/launcher/callback" ];
    postLogoutRedirectUris = [ "https://${kc.domain}/*" ];
    webOrigins = [ "https://${kc.domain}" ];
    secret = {
      file = oidcEnv;
      key = "OIDC_CLIENT_SECRET";
    };
    settings.attributes."pkce.code.challenge.method" = "S256";
  };

  systemd.tmpfiles.rules = [
    "d ${dataDir} 0700 root root -"
  ];

  systemd.services.launcher-oidc-env = {
    description = "Ensure OIDC and session secrets exist for homelab-launcher";
    before = [ "keycloak-realm-sync.service" "homelab-launcher.service" ];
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
    wants = [ "launcher-oidc-env.service" ];
    after = [ "launcher-oidc-env.service" ];
  };

  systemd.services.homelab-launcher = {
    description = "Homelab App Launcher (keycloak.prestonhager.com/)";
    after = [ "network-online.target" "launcher-oidc-env.service" "keycloak-realm-sync.service" "podman-keycloak.service" "caddy.service" ];
    wants = [ "network-online.target" "podman-keycloak.service" ];
    wantedBy = [ "multi-user.target" ];
    environment = {
      LAUNCHER_HOST = "127.0.0.1";
      LAUNCHER_PORT = toString port;
      LAUNCHER_PUBLIC_URL = "https://${kc.domain}";
      KEYCLOAK_URL = "https://${kc.domain}";
      KEYCLOAK_REALM = kc.realm;
      LAUNCHER_OIDC_ENV = oidcEnv;
      LAUNCHER_CLIENT_ID = "launcher";
      HOMEPAGE_ASSETS_DIR = "${homepageSite}/assets";
    };
    serviceConfig = {
      ExecStart = "${pkgs.python3}/bin/python3 ${appDir}/server.py";
      Restart = "on-failure";
      RestartSec = 5;
      NoNewPrivileges = true;
      ProtectSystem = "strict";
      ProtectHome = true;
      PrivateTmp = true;
      ProtectKernelModules = true;
      ProtectKernelLogs = true;
      ProtectClock = true;
      RestrictRealtime = true;
      RestrictAddressFamilies = [ "AF_UNIX" "AF_INET" "AF_INET6" ];
    };
  };
}
