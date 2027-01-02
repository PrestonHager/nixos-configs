# Keycloak login for the Homebridge UI (docs/homebridge-ace.md).
#
# config-ui-x has no OIDC support, so:
#   browser -> Caddy homebridge.prestonhager.com (LAN-only)
#           -> forward_auth oauth2-proxy (Keycloak, group homebridge_admin)
#           -> UI on 127.0.0.1:8581 with auth "none"
# The UI listens on loopback only, so nothing on the LAN can skip the login.
# HAP and mDNS are unaffected.
{ config, lib, pkgs, ... }:

let
  cfg = config.homelab.homebridge;
  hb = config.services.homebridge;
  kc = import ../auth/keycloak-lib.nix;
  caddyLib = import ../caddy/lib.nix;

  domain = "homebridge.prestonhager.com";
  publicUrl = "https://${domain}";
  clientId = "homebridge";
  adminGroup = "homebridge_admin";
  # 4180 pterodactyl, 4181 openclaw (both oauth2-proxy, currently off).
  proxyListen = "127.0.0.1:4182";

  # Client and cookie secrets are generated here, not kept in sops:
  # keycloak-realm-sync sets the Keycloak client to whatever this file says.
  secretsDir = "/var/lib/homebridge-oauth";
  envFile = "${secretsDir}/oauth.env";

  proxyScript = pkgs.writeShellScript "homebridge-oauth2-proxy" ''
    set -euo pipefail
    env="$CREDENTIALS_DIRECTORY/oauth.env"
    clientSecret=$(grep -m1 '^HOMEBRIDGE_OIDC_CLIENT_SECRET=' "$env" | cut -d= -f2-)
    cookieSecret=$(grep -m1 '^OAUTH2_PROXY_COOKIE_SECRET=' "$env" | cut -d= -f2-)
    # Secrets through the environment, not argv (visible in ps).
    export OAUTH2_PROXY_CLIENT_SECRET="$clientSecret"
    export OAUTH2_PROXY_COOKIE_SECRET="$cookieSecret"
    exec ${pkgs.oauth2-proxy}/bin/oauth2-proxy \
      --provider=oidc \
      --provider-display-name=Keycloak \
      --oidc-issuer-url=${kc.issuer} \
      --client-id=${clientId} \
      --redirect-url=${publicUrl}/oauth2/callback \
      --upstream=static://202 \
      --http-address=${proxyListen} \
      --reverse-proxy=true \
      --trusted-proxy-ip=127.0.0.1/32 \
      --code-challenge-method=S256 \
      --cookie-secure=true \
      --cookie-name=_homebridge_oauth2 \
      --cookie-domain=${domain} \
      --whitelist-domain=${domain} \
      --email-domain=* \
      --scope="openid profile email groups" \
      --oidc-groups-claim=groups \
      --allowed-group=${adminGroup} \
      --skip-provider-button=true \
      --pass-user-headers=false \
      --set-xauthrequest=true
  '';
in
{
  options.homelab.homebridge.sso.enable = lib.mkOption {
    type = lib.types.bool;
    default = true;
    description = "Keycloak login (group ${adminGroup}) in front of the UI at ${publicUrl}.";
  };

  config = lib.mkIf (cfg.enable && cfg.sso.enable) {
    homelab.keycloak.groups = [ adminGroup ];
    homelab.keycloak.clients.${clientId} = {
      name = "Homebridge";
      baseUrl = publicUrl;
      consoleGroups = [ adminGroup ];
      redirectUris = [ "${publicUrl}/oauth2/callback" ];
      postLogoutRedirectUris = [ "${publicUrl}/*" ];
      secret = { file = envFile; key = "HOMEBRIDGE_OIDC_CLIENT_SECRET"; };
    };

    services.homebridge.uiSettings = {
      host = "127.0.0.1";
      # oauth2-proxy has already checked the user and the group.
      auth = lib.mkForce "none";
    };

    systemd.services.homebridge-oauth-secrets = {
      description = "Generate the Homebridge oauth2-proxy client and cookie secrets";
      before = [ "keycloak-realm-sync.service" "homebridge-oauth2-proxy.service" ];
      wantedBy = [ "multi-user.target" "keycloak-realm-sync.service" ];
      serviceConfig = {
        Type = "oneshot";
        RemainAfterExit = true;
        UMask = "0077";
        StateDirectory = "homebridge-oauth";
        StateDirectoryMode = "0700";
      };
      script = ''
        if [ ! -s ${envFile} ]; then
          gen() { ${pkgs.openssl}/bin/openssl rand -base64 32 | tr '+/' '-_' | tr -d '=\n'; }
          printf 'HOMEBRIDGE_OIDC_CLIENT_SECRET=%s\nOAUTH2_PROXY_COOKIE_SECRET=%s\n' "$(gen)" "$(gen)" > ${envFile}
        fi
      '';
    };

    systemd.services.homebridge-oauth2-proxy = {
      description = "oauth2-proxy for the Homebridge UI (Keycloak SSO)";
      after = [ "network-online.target" "homebridge-oauth-secrets.service" "keycloak-realm-sync.service" ];
      wants = [ "network-online.target" ];
      requires = [ "homebridge-oauth-secrets.service" ];
      wantedBy = [ "multi-user.target" ];
      path = [ pkgs.gnugrep pkgs.coreutils ];
      serviceConfig = {
        ExecStart = proxyScript;
        Restart = "on-failure";
        RestartSec = "10s";
        DynamicUser = true;
        # Read the root-owned env file before dropping to the dynamic user.
        LoadCredential = "oauth.env:${envFile}";
      };
    };

    # Strictly the home LAN (and ace itself): not the tailnet or the VPN,
    # unlike caddyLib.lanOnly.
    services.caddy.virtualHosts.${domain}.extraConfig = ''
      ${caddyLib.securityHeaders}
      @homelab_lan remote_ip 127.0.0.0/8 ::1/128 192.168.5.0/24
      ${caddyLib.lanGuard ''
        handle /oauth2/* {
          reverse_proxy ${proxyListen} {
            header_up X-Real-IP {remote_host}
          }
        }
        handle {
          forward_auth ${proxyListen} {
            uri /oauth2/auth
            header_up X-Real-IP {remote_host}
            @unauth status 401
            handle_response @unauth {
              redir * /oauth2/start?rd={http.request.orig_uri.path} 302
            }
          }
          reverse_proxy 127.0.0.1:${toString hb.uiSettings.port}
        }
      ''}
    '';
  };
}
