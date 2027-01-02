{ ... }:

# LAN/tailnet/VPN-only one-step user onboarding GUI (nixos/services/onboard.nix).
let
  caddyLib = import ./lib.nix;
in
{
  services.caddy.virtualHosts."onboard.prestonhager.com".extraConfig = ''
    ${caddyLib.securityHeaders}
    ${caddyLib.lanOnly ''
      reverse_proxy http://127.0.0.1:8095
    ''}
  '';
}
