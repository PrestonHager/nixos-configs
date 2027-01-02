{ config, ... }:

let
  caddyLib = import ./lib.nix;
in
{
  services.caddy = {
    virtualHosts."grafana.prestonhager.com".extraConfig = ''
      ${caddyLib.securityHeaders}
      ${caddyLib.lanOnly ''
        # Prometheus scrapes Grafana on the podman0 gateway; keep metrics off the proxy.
        @metrics path /metrics /metrics/*
        respond @metrics 404
        reverse_proxy http://127.0.0.1:8082
      ''}
    '';
  };
}
