# Shared MCP servers at https://mcp.prestonhager.com/<name>/mcp (LAN only).
# Any Claude session can use them, and so does the homelab dashboard. Docs and
# .mcp.json snippets: docs/site/src/ace/mcp.md.
#
# Each server is a nixpkgs package run as a sandboxed systemd service on
# loopback, not a container: there's no image to build, and they reach
# Grafana on loopback like Caddy does. Caddy is the only way in. It checks a
# per-server bearer token (sops, secrets/hosts/ace/mcp.yaml) on every request.
#
# Write tools are mostly off: github-mcp-server runs with --read-only and
# mcp-grafana with -disable-write. The CalDAV server has create_event on,
# since the dashboard adds events through it behind a one-click confirm.
# Claude's level 1 answers still can't use it, they only get read tools.
{ config, pkgs, lib, inputs, ... }:

let
  sops-path = builtins.toString inputs.nix-secrets;
  sopsFile = "${sops-path}/secrets/hosts/ace/mcp.yaml";
  caddyLib = import ./caddy/lib.nix;
  ph = config.sops.placeholder;

  # Loopback port for each server. 8082 is Grafana, so start well clear of it.
  ports = {
    github = 8111;
    grafana = 8112;
    nixos = 8113;
    caldav = 8114;
  };

  # The same sandbox for every server: its own throwaway user, a read-only
  # system, no capabilities, and a memory cap.
  sandbox = {
    DynamicUser = true;
    ProtectSystem = "strict";
    ProtectHome = true;
    PrivateTmp = true;
    PrivateDevices = true;
    NoNewPrivileges = true;
    CapabilityBoundingSet = "";
    AmbientCapabilities = "";
    RestrictAddressFamilies = [ "AF_INET" "AF_INET6" "AF_UNIX" ];
    RestrictNamespaces = true;
    RestrictRealtime = true;
    LockPersonality = true;
    ProtectKernelTunables = true;
    ProtectKernelModules = true;
    ProtectKernelLogs = true;
    ProtectControlGroups = true;
    ProtectClock = true;
    ProtectHostname = true;
    SystemCallArchitectures = "native";
    MemoryMax = "384M";
    Restart = "on-failure";
    RestartSec = 5;
  };

  # One Caddy route: the token has to match (and can't be empty), then the
  # prefix comes off and the request goes to the server's /mcp.
  route = name: extra: ''
    handle /${name}/* {
      @authed_${name} expression `{env.MCP_TOKEN_${lib.toUpper name}} != "" && {header.Authorization} == "Bearer " + {env.MCP_TOKEN_${lib.toUpper name}}`
      handle @authed_${name} {
        uri strip_prefix /${name}
        reverse_proxy 127.0.0.1:${toString ports.${name}} {
          ${extra}
        }
      }
      respond "missing or wrong bearer token" 401
    }
  '';

  secret = key: {
    inherit sopsFile key;
  };
in
{
  sops.secrets = {
    "mcp-token-github" = secret "mcp-token-github";
    "mcp-token-grafana" = secret "mcp-token-grafana";
    "mcp-token-nixos" = secret "mcp-token-nixos";
    "mcp-token-caldav" = secret "mcp-token-caldav";
    "github-mcp-pat" = secret "github-mcp-pat";
    "grafana-mcp-token" = secret "grafana-mcp-token";
    "icloud-caldav-username" = secret "icloud-caldav-username";
    "icloud-caldav-password" = secret "icloud-caldav-password";
  };

  # Caddy checks the tokens and holds the GitHub PAT, read from its environment.
  sops.templates."caddy-mcp.env" = {
    content = ''
      MCP_TOKEN_GITHUB=${ph."mcp-token-github"}
      MCP_TOKEN_GRAFANA=${ph."mcp-token-grafana"}
      MCP_TOKEN_NIXOS=${ph."mcp-token-nixos"}
      MCP_TOKEN_CALDAV=${ph."mcp-token-caldav"}
      GITHUB_MCP_PAT=${ph."github-mcp-pat"}
    '';
    restartUnits = [ "caddy.service" ];
  };
  systemd.services.caddy.serviceConfig.EnvironmentFile = lib.mkAfter [ config.sops.templates."caddy-mcp.env".path ];

  sops.templates."mcp-grafana.env" = {
    content = ''
      GRAFANA_SERVICE_ACCOUNT_TOKEN=${ph."grafana-mcp-token"}
    '';
    restartUnits = [ "mcp-grafana.service" ];
  };

  # GitHub: github-mcp-server's http mode takes the GitHub token from each
  # request's Authorization header. Caddy swaps our bearer token for the PAT.
  systemd.services.mcp-github = {
    description = "GitHub MCP server";
    wantedBy = [ "multi-user.target" ];
    after = [ "network-online.target" ];
    wants = [ "network-online.target" ];
    serviceConfig = sandbox // {
      ExecStart = lib.concatStringsSep " " [
        "${pkgs.github-mcp-server}/bin/github-mcp-server http"
        "--listen-host 127.0.0.1 --port ${toString ports.github}"
        "--read-only"
        "--toolsets repos,issues,pull_requests,notifications,actions"
      ];
    };
  };

  # Grafana: the official server, as the "mcp" service account (Viewer).
  # Caddy sends Host as the loopback address, which is what it accepts
  # (github-mcp-server checks it the same way).
  systemd.services.mcp-grafana = {
    description = "Grafana MCP server";
    wantedBy = [ "multi-user.target" ];
    after = [ "network-online.target" ];
    wants = [ "network-online.target" ];
    environment.GRAFANA_URL = "https://grafana.prestonhager.com";
    serviceConfig = sandbox // {
      EnvironmentFile = config.sops.templates."mcp-grafana.env".path;
      ExecStart = "${pkgs.mcp-grafana}/bin/mcp-grafana -t streamable-http -address 127.0.0.1:${toString ports.grafana} -disable-write";
    };
  };

  sops.templates."mcp-caldav.env" = {
    content = ''
      CALDAV_USERNAME=${ph."icloud-caldav-username"}
      CALDAV_PASSWORD=${ph."icloud-caldav-password"}
    '';
    restartUnits = [ "mcp-caldav.service" ];
  };

  # CalDAV: iCloud calendars. The server lives in the homelab-dashboard repo
  # (src/server/caldav), so it comes from that flake input.
  systemd.services.mcp-caldav = {
    description = "CalDAV (iCloud) MCP server";
    wantedBy = [ "multi-user.target" ];
    after = [ "network-online.target" ];
    wants = [ "network-online.target" ];
    environment = {
      CALDAV_URL = "https://caldav.icloud.com";
      CALDAV_TIMEZONE = config.time.timeZone;
      CALDAV_MCP_HOST = "127.0.0.1";
      CALDAV_MCP_PORT = toString ports.caldav;
      CALDAV_ALLOW_WRITE = "true";
      SSL_CERT_FILE = "${pkgs.cacert}/etc/ssl/certs/ca-bundle.crt";
    };
    serviceConfig = sandbox // {
      EnvironmentFile = config.sops.templates."mcp-caldav.env".path;
      ExecStart = "${pkgs.nodejs_24}/bin/node ${inputs.homelab-dashboard.packages.${pkgs.stdenv.hostPlatform.system}.default}/lib/node_modules/homelab-dashboard/dist/server/caldav/main.js";
    };
  };

  # NixOS: packages, options and docs from search.nixos.org and friends.
  systemd.services.mcp-nixos = {
    description = "NixOS MCP server";
    wantedBy = [ "multi-user.target" ];
    after = [ "network-online.target" ];
    wants = [ "network-online.target" ];
    environment = {
      MCP_NIXOS_TRANSPORT = "http";
      MCP_NIXOS_HOST = "127.0.0.1";
      MCP_NIXOS_PORT = toString ports.nixos;
      MCP_NIXOS_PATH = "/mcp";
      # Its caches go in /var/cache/mcp-nixos, the rest of the system is read-only.
      XDG_CACHE_HOME = "/var/cache/mcp-nixos";
      HOME = "/var/cache/mcp-nixos";
      FASTMCP_SHOW_CLI_BANNER = "false";
      FASTMCP_CHECK_FOR_UPDATES = "off";
    };
    serviceConfig = sandbox // {
      CacheDirectory = "mcp-nixos";
      ExecStart = "${pkgs.mcp-nixos}/bin/mcp-nixos";
    };
  };

  # The dashboard reaches the servers through Caddy too, with the same tokens.
  # It also gets the GitHub PAT itself, for the inbox widget, since marking
  # notifications read is a write and the GitHub MCP server is read-only.
  sops.templates."dashboard-mcp.env" = {
    content = "MCP_SERVERS=" + builtins.toJSON {
      nixos = { url = "https://mcp.prestonhager.com/nixos/mcp"; token = ph."mcp-token-nixos"; };
      grafana = { url = "https://mcp.prestonhager.com/grafana/mcp"; token = ph."mcp-token-grafana"; };
      github = { url = "https://mcp.prestonhager.com/github/mcp"; token = ph."mcp-token-github"; };
      caldav = { url = "https://mcp.prestonhager.com/caldav/mcp"; token = ph."mcp-token-caldav"; };
    } + "
GITHUB_TOKEN=${ph."github-mcp-pat"}
";
    restartUnits = [ "podman-dashboard.service" ];
  };

  services.caddy.virtualHosts."mcp.prestonhager.com".extraConfig = ''
    ${caddyLib.securityHeaders}
    # The LAN, plus the podman bridge so the dashboard container can get in.
    # That's safe here, unlike other vhosts, because every route needs a token.
    @mcp_clients remote_ip ${caddyLib.lanRangesStr} 10.88.0.0/16
    handle @mcp_clients {
      ${route "github" ''
        header_up Authorization "Bearer {env.GITHUB_MCP_PAT}"
        header_up Host 127.0.0.1:${toString ports.github}
      ''}
      ${route "grafana" ''header_up Host 127.0.0.1:${toString ports.grafana}''}
      ${route "nixos" ""}
      ${route "caldav" ""}
      respond "unknown MCP server" 404
    }
    handle {
      respond 403
    }
  '';
}
