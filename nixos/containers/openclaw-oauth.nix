{ config, pkgs, inputs, ... }:
# Not imported at the moment (OpenClaw is disabled; see nixos/containers/default.nix).
# SSO through Keycloak (client `openclaw`, realm homelab), synced by
# keycloak-realm-sync once this module is imported again.

let
  sops-path = builtins.toString inputs.nix-secrets;
  kc = import ../auth/keycloak-lib.nix;
  ssoClientId = "openclaw";
  aiPublicUrl = "https://ai.prestonhager.com";
  aiDomain = "ai.prestonhager.com";
  oauthRedirectUri = "${aiPublicUrl}/oauth2/callback";
  oauthProxyListen = "127.0.0.1:4181";

  oauthEnvFile = config.sops.secrets."openclaw-oauth-env".path;

  oauth2ProxyScript = pkgs.writeShellScript "openclaw-oauth2-proxy" ''
    set -euo pipefail
    # shellcheck disable=SC1090
    source "${oauthEnvFile}"
    if [ -z "''${OPENCLAW_OIDC_CLIENT_SECRET:-}" ] || [ -z "''${OAUTH2_PROXY_COOKIE_SECRET:-}" ]; then
      echo "openclaw-oauth2-proxy: missing OIDC credentials in openclaw-oauth-env" >&2
      exit 1
    fi
    exec ${pkgs.oauth2-proxy}/bin/oauth2-proxy \
      --provider=oidc \
      --oidc-issuer-url=${kc.issuer} \
      --client-id=${ssoClientId} \
      --client-secret="$OPENCLAW_OIDC_CLIENT_SECRET" \
      --redirect-url=${oauthRedirectUri} \
      --upstream=http://127.0.0.1:18789/ \
      --http-address=${oauthProxyListen} \
      --cookie-secret="$OAUTH2_PROXY_COOKIE_SECRET" \
      --email-domain=* \
      --cookie-secure=true \
      --set-xauthrequest=true \
      --pass-user-headers=true \
      --pass-host-header=true \
      --user-id-claim=email \
      --whitelist-domain=${aiDomain} \
      --provider-display-name=Keycloak \
      --scope="openid profile email" \
      --reverse-proxy=true \
      --trusted-proxy-ip=127.0.0.1/32 \
      --real-client-ip-header=X-Real-IP \
      --request-logging=true \
      --skip-provider-button=true \
      --skip-auth-route=GET=^/oauth2/start$ \
      --skip-auth-route=GET=^/oauth2/sign_in$ \
      --skip-auth-route=GET=^/oauth2/static/.*$
  '';
in
{
  homelab.keycloak.clients.${ssoClientId} = {
    name = "OpenClaw";
    redirectUris = [ oauthRedirectUri ];
    secret = { file = oauthEnvFile; key = "OPENCLAW_OIDC_CLIENT_SECRET"; };
  };

  sops.secrets = {
    "openclaw-oauth-env" = {
      sopsFile = "${sops-path}/secrets/containers/openclaw-oauth.yaml";
      key = "openclaw-oauth-env";
    };
  };

  systemd.services.openclaw-oauth2-proxy = {
    description = "oauth2-proxy for OpenClaw AI portal Keycloak SSO";
    after = [
      "network-online.target"
      "sops-nix.service"
    ];
    wants = [ "network-online.target" ];
    wantedBy = [ "multi-user.target" ];
    serviceConfig = {
      Type = "simple";
      ExecStart = oauth2ProxyScript;
      Restart = "on-failure";
      RestartSec = "5s";
    };
  };
}
