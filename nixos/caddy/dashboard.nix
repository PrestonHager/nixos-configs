# dash.prestonhager.com: the homelab dashboard (nixos/containers/dashboard.nix).
# LAN, tailnet and WireGuard only; the app does its own Keycloak login.
{ config, ... }:

let
  caddyLib = import ./lib.nix;
in
{
  services.caddy.virtualHosts."dash.prestonhager.com".extraConfig = ''
    ${caddyLib.securityHeaders}
    ${caddyLib.lanOnly ''
      reverse_proxy http://127.0.0.1:8092
    ''}
  '';
}
