{ lib, ... }:
let
  baseModules = {
    http_2xx = {
      prober = "http";
      timeout = "15s";
      http = {
        valid_status_codes = [ 200 301 302 403 ];
        preferred_ip_protocol = "ip4";
        tls_config.insecure_skip_verify = false;
      };
    };
    http_local = {
      prober = "http";
      timeout = "10s";
      http = {
        valid_status_codes = [ 200 301 302 403 404 ];
        preferred_ip_protocol = "ip4";
      };
    };
    # Wings API returns 401 without a panel token — that is healthy.
    http_wings = {
      prober = "http";
      timeout = "15s";
      http = {
        valid_status_codes = [ 200 401 403 ];
        preferred_ip_protocol = "ip4";
        tls_config.insecure_skip_verify = false;
      };
    };
    tcp_connect = {
      prober = "tcp";
      timeout = "5s";
    };
    # WAN path: ping the Xfinity gateway and public anycast addresses
    # (docs/incident-2026-12-23-wan-outage.md). Needs CAP_NET_RAW, which the
    # NixOS blackbox exporter unit already has.
    icmp_wan = {
      prober = "icmp";
      timeout = "5s";
      icmp.preferred_ip_protocol = "ip4";
    };
    # Recursion through Technitium for a name it is not authoritative for, so
    # the answer has to come from the forwarders. The LAN DNS checks only ask
    # for split-horizon names and stayed green through a whole WAN outage.
    dns_public_recursion = {
      prober = "dns";
      timeout = "5s";
      dns = {
        query_name = "one.one.one.one";
        query_type = "A";
        transport_protocol = "udp";
        preferred_ip_protocol = "ip4";
        valid_rcodes = [ "NOERROR" ];
        validate_answer_rrs.fail_if_none_matches_regexp = [ ".*\\sIN\\s+A\\s+1\\.(1\\.1|0\\.0)\\.1$" ];
      };
    };
  };
in {
  blackboxYml = lib.generators.toYAML { } {
    modules = baseModules;
  };
}
