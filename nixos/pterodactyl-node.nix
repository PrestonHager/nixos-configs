# Pterodactyl Wings node module (reusable opt-in counterpart to
# nixos/coolify-node.nix).
#
# Lets any new host run Pterodactyl Wings — either standalone (Wings only) or
# alongside nixos/coolify-node.nix (Wings + Coolify on the same Docker daemon)
# — without adding the hostname to the legacy hosts/pterodactyl-nodes/* maps.
#
# Existing hosts (crux, elara, nova, zenith) continue using
# hosts/pterodactyl-nodes/default.nix unchanged.
#
# See docs/add-new-server.md for the ace-side steps (Caddy cert, NFS export,
# Technitium DNS, Blueprint node_fqdn_map, and Panel node registration).
{ config, inputs, lib, pkgs, ... }:

let
  cfg = config.homelab.pterodactylNode;
  sops-path = builtins.toString inputs.nix-secrets;
  share = "/mnt/pterodactyl-share";
  mountUnit = "mnt-pterodactyl\\x2dshare.mount";
in
{
  options.homelab.pterodactylNode = {
    enable = lib.mkEnableOption "Pterodactyl Wings node daemon and supporting services";

    domain = lib.mkOption {
      type = lib.types.str;
      default = "${config.networking.hostName}.lc1.nm.us.prestonhager.com";
      example = "vega.lc1.nm.us.prestonhager.com";
      description = "FQDN used by the Panel and Caddy TLS certificate for this Wings node.";
    };

    nfsExport = lib.mkOption {
      type = lib.types.str;
      default = "ace.internal.prestonhager.com:/export/pterodactyl-${config.networking.hostName}";
      example = "ace.internal.prestonhager.com:/export/pterodactyl-vega";
      description = "Read-only NFSv4 export on ace supplying Let's Encrypt certs for Wings.";
    };

    mountNfsCerts = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = "Mount the NFS cert share from ace and symlink /etc/letsencrypt/live.";
    };

    enableMariaDB = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = "Run a local MariaDB instance on 127.0.0.1:3306 for game-server databases.";
    };

    enableCifs = lib.mkOption {
      type = lib.types.bool;
      default = false;
      description = "Install cifs-utils for optional SMB/CIFS mounts.";
    };

    openFirewall = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = "Open TCP 443 (Wings API) and TCP 2022 (Wings SFTP) on the host firewall.";
    };
  };

  config = lib.mkIf cfg.enable {
    sops.secrets."pterodactyl-db-password" = lib.mkIf cfg.enableMariaDB {
      sopsFile = "${sops-path}/secrets/pterodactyl.yaml";
      mode = "0400";
    };

    virtualisation.docker = {
      enable = lib.mkDefault true;
      # Keep game-server containers running when dockerd restarts on a rebuild.
      liveRestore = lib.mkDefault true;
    };

    environment.systemPackages = [
      inputs.pterodactyl-wings.packages.x86_64-linux.wings
    ] ++ lib.optional cfg.enableCifs pkgs.cifs-utils;

    systemd.tmpfiles.rules = [
      "d /etc/pterodactyl 0750 pterodactyl pterodactyl -"
      "d /var/lib/pterodactyl 0750 pterodactyl pterodactyl -"
      "d /var/lib/pterodactyl/volumes 0750 pterodactyl pterodactyl -"
      "d /var/lib/pterodactyl/archives 0750 pterodactyl pterodactyl -"
      "d /var/lib/pterodactyl/backups 0750 pterodactyl pterodactyl -"
      "d /var/log/pterodactyl 0750 pterodactyl pterodactyl -"
      "d /var/log/pterodactyl/install 0750 pterodactyl pterodactyl -"
    ] ++ lib.optional cfg.mountNfsCerts "d ${share} 0755 root root - -";

    fileSystems.${share} = lib.mkIf cfg.mountNfsCerts {
      device = cfg.nfsExport;
      fsType = "nfs4";
      options = [
        "ro"
        "nofail"
        "_netdev"
        "x-systemd.after=network-online.target"
        "x-systemd.requires=network-online.target"
      ];
    };

    boot.supportedFilesystems = lib.optional cfg.mountNfsCerts "nfs";

    systemd.services.link-letsencrypt = lib.mkIf cfg.mountNfsCerts {
      description = "Expose this node's Lets Encrypt certificate for Wings";
      wants = [ mountUnit ];
      after = [ mountUnit "remote-fs.target" ];
      before = [ "wings.service" ];
      wantedBy = [ "multi-user.target" ];
      startLimitIntervalSec = 0;
      path = [ pkgs.util-linux ];
      serviceConfig = {
        Type = "oneshot";
        ExecStart = pkgs.writeShellScript "link-letsencrypt" ''
          set -euo pipefail
          share=${share}
          if ! mountpoint -q "$share"; then
            systemctl start ${lib.escapeShellArg mountUnit} || true
          fi
          if ! mountpoint -q "$share"; then
            echo "$share is not mounted; will retry" >&2
            exit 1
          fi
          cert_dir="$share/${cfg.domain}"
          mkdir -p /etc/letsencrypt
          ln -sfn "$share" /etc/letsencrypt/live
          if [ ! -d "$cert_dir" ]; then
            echo "Certificate directory not ready yet: $cert_dir (live symlink still created)" >&2
          fi
        '';
        RemainAfterExit = true;
        Restart = "on-failure";
        RestartSec = 30;
      };
    };

    systemd.services.pterodactyl-config-perms = {
      description = "Ensure Wings ownership on config and server volumes";
      before = [ "wings.service" ];
      wantedBy = [ "multi-user.target" ];
      serviceConfig = {
        Type = "oneshot";
        ExecStart = pkgs.writeShellScript "pterodactyl-config-perms" ''
          if [ -f /etc/pterodactyl/config.yml ]; then
            chown pterodactyl:pterodactyl /etc/pterodactyl/config.yml
            chmod 0640 /etc/pterodactyl/config.yml
          fi
          if [ -d /var/lib/pterodactyl ]; then
            chown -R pterodactyl:pterodactyl /var/lib/pterodactyl
            find /var/lib/pterodactyl -type d -exec chmod 0750 {} +
            find /var/lib/pterodactyl -maxdepth 1 -type f -exec chmod 0640 {} +
            find /var/lib/pterodactyl/archives /var/lib/pterodactyl/backups -type f -exec chmod 0640 {} + 2>/dev/null || true
            find /var/lib/pterodactyl/volumes -type f -name '*.sh' -exec chmod u+x {} + 2>/dev/null || true
            find /var/lib/pterodactyl/volumes -type f -name VintagestoryServer -exec chmod u+x {} + 2>/dev/null || true
          fi
          if [ -d /var/log/pterodactyl ]; then
            chown -R pterodactyl:pterodactyl /var/log/pterodactyl
            find /var/log/pterodactyl -type d -exec chmod 0750 {} +
            find /var/log/pterodactyl -type f -exec chmod 0640 {} +
          fi
        '';
      };
    };

    systemd.timers.pterodactyl-config-perms = {
      description = "Reconcile Pterodactyl volume ownership after Docker installs";
      wantedBy = [ "timers.target" ];
      timerConfig = {
        OnBootSec = "2min";
        OnUnitActiveSec = "5min";
      };
    };

    systemd.services.wings = {
      enable = true;
      description = "Daemon for the Pterodactyl Wings binary";
      after = [ "docker.service" "pterodactyl-config-perms.service" ]
        ++ lib.optional cfg.mountNfsCerts "link-letsencrypt.service";
      wants = [ "pterodactyl-config-perms.service" ]
        ++ lib.optional cfg.mountNfsCerts "link-letsencrypt.service";
      restartTriggers = [
        (lib.concatStringsSep "," config.users.users.pterodactyl.extraGroups)
      ];
      startLimitIntervalSec = 60;
      startLimitBurst = 10;
      serviceConfig = {
        User = "pterodactyl";
        Group = "pterodactyl";
        WorkingDirectory = "/etc/pterodactyl";
        ExecStart = "${inputs.pterodactyl-wings.packages.x86_64-linux.wings}/bin/wings";
        RuntimeDirectory = "wings";
        RuntimeDirectoryMode = "0755";
        PIDFile = "/run/wings/daemon.pid";
        AmbientCapabilities = [ "CAP_NET_BIND_SERVICE" ];
        CapabilityBoundingSet = [ "CAP_NET_BIND_SERVICE" ];
        Restart = "on-failure";
        RestartSec = 10;
      };
      wantedBy = [ "multi-user.target" ];
    };

    users.users.pterodactyl = {
      isSystemUser = true;
      group = "pterodactyl";
      # `users` (gid 100) lets Wings read its 0640 root:users TLS key over NFS.
      extraGroups = [ "systemd-journal" "docker" "users" ];
    };
    users.groups.pterodactyl = { };

    services.mysql = lib.mkIf cfg.enableMariaDB {
      enable = true;
      package = pkgs.mariadb;
      dataDir = "/var/lib/mysql";
      settings.mysqld = {
        sql_mode = "NO_ENGINE_SUBSTITUTION";
        bind_address = "127.0.0.1";
        port = 3306;
      };
    };

    systemd.services."mysql-set-pterodactyl-password" = lib.mkIf cfg.enableMariaDB {
      description = "Ensure MariaDB user/password for pterodactyl";
      after = [ "mysql.service" ];
      requires = [ "mysql.service" ];
      serviceConfig = {
        Type = "oneshot";
        User = "root";
        ExecStart = pkgs.writeShellScript "set-pterodactyl-db-password" ''
          PASS="$(cat ${config.sops.secrets."pterodactyl-db-password".path})"
          PASS_ESC="$(printf '%s' "$PASS" | sed "s/'/''''/g")"
          {
            printf "CREATE DATABASE IF NOT EXISTS pterodactyl;\n"
            printf "DROP USER IF EXISTS 'pterodactyl'@'%%';\n"
            printf "CREATE USER IF NOT EXISTS 'pterodactyl'@'localhost' IDENTIFIED BY '%s';\n" "$PASS_ESC"
            printf "ALTER USER 'pterodactyl'@'localhost' IDENTIFIED BY '%s';\n" "$PASS_ESC"
            printf "GRANT ALL PRIVILEGES ON pterodactyl.* TO 'pterodactyl'@'localhost';\n"
            printf "FLUSH PRIVILEGES;\n"
          } | ${pkgs.mariadb}/bin/mysql -u root
        '';
        Restart = "no";
      };
      wantedBy = [ "multi-user.target" ];
      restartTriggers = [
        config.sops.secrets."pterodactyl-db-password".path
      ];
    };

    networking.firewall = lib.mkIf cfg.openFirewall {
      enable = lib.mkDefault true;
      checkReversePath = lib.mkDefault "loose";
      allowedTCPPorts = [ 443 2022 ];
      extraCommands = lib.mkAfter ''
        iptables -C nixos-fw -m conntrack --ctstate RELATED,ESTABLISHED -j nixos-fw-accept 2>/dev/null \
          || iptables -A nixos-fw -m conntrack --ctstate RELATED,ESTABLISHED -j nixos-fw-accept
      '';
    };

    homelab.security.containerEgress = {
      enable = lib.mkDefault true;
      bridges = [ "pterodactyl0" "docker0" "br+" ];
    };
  };
}
