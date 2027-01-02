# mediawikiUpgrade: pass config.homelab.mediawiki.enableUpgrade from the importer
# (nixos/monitoring/default.nix) to probe upgrade.loftiawiki.org while the
# staging pod exists. Defaults to off, matching the option's default.
{ lib, mediawikiUpgrade ? false, ... }:
let
  hostGateway = "10.88.0.1";
  lanIp = "192.168.5.5";
  cruxBlackbox = "192.168.5.6:9115";
  cruxBlackboxCfg = import ./crux-blackbox-config.nix { inherit lib; };
  # Servers with their own dashboards (lan-servers.nix): node_exporter scrapes,
  # extra TCP probes and the lifecycle label that keeps planned/disconnected
  # hosts out of the LAN uptime % and the scrape-down alert.
  lanServers = import ./lan-servers.nix;
  lifecycleOf = host: if lanServers ? ${host} then lanServers.${host}.lifecycle else "active";
  probeTier = lifecycle: if lifecycle == "active" then "essential" else "non-essential";
  lanServerProbes = lib.concatLists (lib.mapAttrsToList (host: s:
    map (pr: {
      targets = [ "${s.ip}:${toString pr.port}" ];
      labels = {
        inherit host;
        inherit (pr) service;
        service_role = pr.role;
        probe_location = "local";
        service_tier = probeTier s.lifecycle;
        lifecycle = s.lifecycle;
      };
    }) s.probes
    ++ lib.optional (s ? idrac) {
      targets = [ "${s.idrac.ip}:443" ];
      labels = {
        inherit host;
        service = "idrac";
        service_role = "oob";
        probe_location = "local";
        # Out-of-band only: shown, never alerted on or counted as the host.
        service_tier = "non-essential";
        lifecycle = s.idrac.lifecycle;
      };
    }
  ) lanServers);
  nodeHostStaticConfigs = lib.mapAttrsToList (host: s: {
    targets = [ "${s.ip}:9100" ];
    labels = { inherit host; inherit (s) lifecycle; };
  }) (lib.filterAttrs (_: s: s.nodeExporter) lanServers);

  # Essential HTTP targets — included in Health Summary / overall uptime %.
  httpTargetsEssential = [
    "https://panel.prestonhager.com/"
    "https://grafana.prestonhager.com/"
    "https://jellyfin.prestonhager.com/"
    "https://vault.prestonhager.com/"
    "https://wg.prestonhager.com/"
    "https://prometheus.prestonhager.com/"
    "https://loftiawiki.org/"
    "https://matrix.prestonhager.com/_matrix/client/versions"
    # Server logins (nixos/auth/sso-login.nix) need the realm discovery document.
    "https://keycloak.prestonhager.com/realms/homelab/.well-known/openid-configuration"
    "https://cloud.prestonhager.com/"
    "https://dns.prestonhager.com/"
    # Coolify control plane (nixos/containers/coolify.nix).
    "https://coolify.prestonhager.com/api/health"
    # Homelab dashboard (nixos/containers/dashboard.nix).
    "https://dash.prestonhager.com/healthz"
    "http://127.0.0.1/"
  ];

  # Apps deployed through Coolify (https://<name>.apps.prestonhager.com/...).
  # Probed as essential services and listed on the Coolify dashboard.
  coolifyAppTargets = [
  ];

  # Non-essential — still probed and shown in downtime/status, but excluded from Health Summary %.
  httpTargetsNonEssential = [
    "https://test.panel.prestonhager.com/"
  ]
  # Staging vhost, only served while the mediawiki-upgrade pod exists.
  ++ lib.optional mediawikiUpgrade "https://upgrade.loftiawiki.org/";

  tcpTargets = [
    "127.0.0.1:9001"
    "127.0.0.1:9002"
    "127.0.0.1:80"
    "127.0.0.1:443"
  ];

  # Crux host services probed from ace (LAN). Labels drive Crux Service Uptime.
  cruxHttpStaticConfigs = [
    {
      targets = [ "https://crux.lc1.nm.us.prestonhager.com/" ];
      labels = {
        __param_module = "http_wings";
        host = "crux";
        service = "wings";
        service_role = "api";
        probe_location = "local";
        service_tier = "essential";
      };
    }
  ];

  cruxTcpStaticConfigs = [
    {
      targets = [ "192.168.5.6:443" ];
      labels = {
        host = "crux";
        service = "wings";
        service_role = "https";
        probe_location = "local";
        service_tier = "essential";
      };
    }
    {
      targets = [ "192.168.5.6:2022" ];
      labels = {
        host = "crux";
        service = "wings-sftp";
        service_role = "file-transfer";
        probe_location = "local";
        service_tier = "essential";
      };
    }
    {
      targets = [ "192.168.5.6:22" ];
      labels = {
        host = "crux";
        service = "ssh";
        service_role = "management";
        probe_location = "local";
        service_tier = "essential";
      };
    }
    {
      targets = [ "192.168.5.6:9115" ];
      labels = {
        host = "crux";
        service = "blackbox";
        service_role = "monitoring";
        probe_location = "local";
        service_tier = "essential";
      };
    }
    {
      targets = [ "192.168.5.6:9090" ];
      labels = {
        host = "crux";
        service = "prometheus";
        service_role = "monitoring";
        probe_location = "local";
        service_tier = "essential";
      };
    }
  ];

  # LAN host TCP reachability from ace (network topology dashboard).
  lanHostTcpStaticConfigs = [
    {
      # Coolify's Traefik proxy on mars; ace's Caddy forwards Coolify apps here.
      targets = [ "192.168.5.15:80" ];
      labels = {
        host = "mars";
        service = "coolify-proxy";
        service_role = "http";
        probe_location = "local";
        service_tier = "essential";
        lifecycle = lifecycleOf "mars";
      };
    }
    {
      targets = [ "192.168.5.5:443" ];
      labels = {
        host = "ace";
        service = "caddy";
        service_role = "https";
        probe_location = "local";
        service_tier = "essential";
        lifecycle = lifecycleOf "ace";
      };
    }
    {
      targets = [ "192.168.5.7:443" ];
      labels = {
        host = "nova";
        service = "wings";
        service_role = "https";
        probe_location = "local";
        # Nova is currently offline / not a required Ace dependency.
        service_tier = "non-essential";
        lifecycle = lifecycleOf "nova";
      };
    }
    {
      targets = [ "192.168.5.7:22" ];
      labels = {
        host = "nova";
        service = "ssh";
        service_role = "management";
        probe_location = "local";
        # Offline: not physically connected (Wings node, flake #nova).
        service_tier = "non-essential";
        lifecycle = lifecycleOf "nova";
      };
    }
    {
      targets = [ "192.168.5.8:22" ];
      labels = {
        host = "elara";
        service = "ssh";
        service_role = "management";
        probe_location = "local";
        # Offline: physically disconnected as of 2027-01-01 (may replace later).
        service_tier = "non-essential";
        lifecycle = lifecycleOf "elara";
      };
    }
    {
      targets = [ "192.168.5.9:22" ];
      labels = {
        host = "zenith";
        service = "ssh";
        service_role = "management";
        probe_location = "local";
        # Planned Wings node (Dell OptiPlex); SSH not answering yet.
        service_tier = "non-essential";
        lifecycle = lifecycleOf "zenith";
      };
    }
    {
      targets = [ "192.168.5.1:22" ];
      labels = {
        host = "astracap";
        service = "ssh";
        service_role = "management";
        probe_location = "local";
        service_tier = "essential";
        lifecycle = lifecycleOf "astracap";
      };
    }
    {
      targets = [ "192.168.5.3:22" ];
      labels = {
        host = "astraquasar";
        service = "ssh";
        service_role = "management";
        probe_location = "local";
        service_tier = "essential";
        lifecycle = lifecycleOf "astraquasar";
      };
    }
  ];

  lanHttpsTargets = cruxBlackboxCfg.lanHttpTargets;
  lanHostTcpAll = lanHostTcpStaticConfigs ++ lanServerProbes;

  mkBlackboxRelabel = extra: [
    {
      source_labels = [ "__address__" ];
      target_label = "__param_target";
    }
    {
      source_labels = [ "__param_target" ];
      target_label = "instance";
    }
    {
      source_labels = [ "__param_module" ];
      target_label = "module";
    }
    {
      target_label = "__address__";
      replacement = "${hostGateway}:9115";
    }
  ] ++ extra;

  mkCruxBlackboxRelabel = [
    {
      source_labels = [ "__address__" ];
      target_label = "__param_target";
    }
    {
      source_labels = [ "__param_target" ];
      target_label = "instance";
    }
    {
      source_labels = [ "__param_module" ];
      target_label = "module";
    }
    {
      source_labels = [ "vhost" ];
      target_label = "vhost";
    }
    {
      target_label = "__address__";
      replacement = cruxBlackbox;
    }
    {
      target_label = "probe_location";
      replacement = "lan";
    }
    {
      target_label = "probe_source";
      replacement = "crux";
    }
  ];

  lanHttpStaticConfigs = [
    {
      targets = lanHttpsTargets;
      labels = {
        __param_module = "http_2xx";
        probe_location = "lan";
        probe_source = "crux";
        service_tier = "essential";
      };
    }
    {
      targets = [ "http://${lanIp}/" ];
      labels = {
        __param_module = "http_local";
        probe_location = "lan";
        probe_source = "crux";
        service_tier = "essential";
      };
    }
  ];

  lanDnsStaticConfigs = map (entry: {
    targets = [ lanIp ];
    labels = {
      __param_module = entry.module;
      instance = "dns://${lanIp}/${entry.host}";
      probe_location = "lan";
      probe_source = "crux";
      service_tier = "essential";
      vhost = entry.host;
    };
  }) cruxBlackboxCfg.lanDnsChecks;

in {
  prometheusYml = lib.generators.toYAML { } {
    global = {
      scrape_interval = "15s";
      evaluation_interval = "15s";
    };
    scrape_configs = [
      {
        job_name = "prometheus";
        static_configs = [{ targets = [ "localhost:9090" ]; }];
      }
      {
        job_name = "node";
        static_configs = [{ targets = [ "${hostGateway}:9100" ]; }];
      }
      {
        # The other servers' node_exporters (dashboards in the Servers folder).
        # Their firewalls accept :9100 from ace only.
        job_name = "node-hosts";
        static_configs = nodeHostStaticConfigs;
      }
      {
        job_name = "caddy";
        metrics_path = "/metrics";
        # Caddy's admin API is on 127.0.0.1:2019, unreachable from this container;
        # metrics are served on a separate listener (nixos/caddy/default.nix).
        static_configs = [{ targets = [ "${hostGateway}:2020" ]; }];
      }
      {
        job_name = "grafana";
        metrics_path = "/metrics";
        static_configs = [{ targets = [ "${hostGateway}:8082" ]; }];
      }
      {
        job_name = "pushgateway-external";
        honor_labels = true;
        static_configs = [{
          targets = [ "${hostGateway}:9091" ];
          labels = { probe_location = "external"; };
        }];
      }
      {
        job_name = "blackbox-http";
        metrics_path = "/probe";
        params = { module = [ "http_2xx" ]; };
        static_configs = [
          {
            targets = httpTargetsEssential;
            labels = {
              probe_location = "local";
              service_tier = "essential";
            };
          }
          {
            targets = httpTargetsNonEssential;
            labels = {
              probe_location = "local";
              service_tier = "non-essential";
            };
          }
          {
            targets = coolifyAppTargets;
            labels = {
              probe_location = "local";
              service_tier = "essential";
              service = "coolify-app";
            };
          }
        ];
        relabel_configs = mkBlackboxRelabel [
          {
            target_label = "probe_location";
            replacement = "local";
          }
        ];
      }
      {
        job_name = "blackbox-http-lan";
        metrics_path = "/probe";
        static_configs = lanHttpStaticConfigs;
        relabel_configs = mkCruxBlackboxRelabel;
      }
      {
        job_name = "blackbox-dns-lan";
        metrics_path = "/probe";
        static_configs = lanDnsStaticConfigs;
        relabel_configs = mkCruxBlackboxRelabel;
      }
      {
        job_name = "blackbox-tcp";
        metrics_path = "/probe";
        params = { module = [ "tcp_connect" ]; };
        static_configs = [{
          targets = tcpTargets;
          labels = {
            probe_location = "local";
            service_tier = "essential";
          };
        }];
        relabel_configs = mkBlackboxRelabel [
          {
            target_label = "probe_location";
            replacement = "local";
          }
        ];
      }
      {
        job_name = "blackbox-http-crux";
        metrics_path = "/probe";
        static_configs = cruxHttpStaticConfigs;
        relabel_configs = mkBlackboxRelabel [
          {
            target_label = "probe_location";
            replacement = "local";
          }
          {
            target_label = "host";
            replacement = "crux";
          }
        ];
      }
      {
        job_name = "blackbox-tcp-crux";
        metrics_path = "/probe";
        params = { module = [ "tcp_connect" ]; };
        static_configs = cruxTcpStaticConfigs;
        relabel_configs = mkBlackboxRelabel [
          {
            target_label = "probe_location";
            replacement = "local";
          }
          {
            target_label = "host";
            replacement = "crux";
          }
        ];
      }
      # WAN reachability (docs/incident-2026-12-23-wan-outage.md). hop says where
      # the path broke: isp-gateway is the Xfinity box on Astracap's WAN side,
      # internet is past the ISP. probe_location "wan" keeps these out of the
      # LAN service-down alert; ace_wan_down and ace_isp_gateway_down cover them.
      {
        job_name = "blackbox-wan";
        metrics_path = "/probe";
        scrape_interval = "30s";
        static_configs = [
          {
            targets = [ "10.0.0.1" ];
            labels = { __param_module = "icmp_wan"; probe_location = "wan"; hop = "isp-gateway"; };
          }
          {
            targets = [ "1.1.1.1" "8.8.8.8" ];
            labels = { __param_module = "icmp_wan"; probe_location = "wan"; hop = "internet"; };
          }
          {
            targets = [ "${lanIp}" ];
            labels = { __param_module = "dns_public_recursion"; probe_location = "wan"; hop = "upstream-dns"; };
          }
        ];
        relabel_configs = mkBlackboxRelabel [ ];
      }
      {
        job_name = "blackbox-tcp-lan-hosts";
        metrics_path = "/probe";
        params = { module = [ "tcp_connect" ]; };
        static_configs = lanHostTcpAll;
        relabel_configs = mkBlackboxRelabel [
          {
            target_label = "probe_location";
            replacement = "local";
          }
        ];
      }
      {
        job_name = "wg-portal";
        scrape_interval = "60s";
        # The vhost name resolves to loopback inside the container (host /etc/hosts);
        # scrape wg-portal's published metrics port on the podman0 gateway instead.
        static_configs = [{ targets = [ "${hostGateway}:8787" ]; }];
      }
    ];
  };
}
