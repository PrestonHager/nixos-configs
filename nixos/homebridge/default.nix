# Homebridge (HomeKit bridge) on ace, LAN-only. docs/homebridge-ace.md
#
# Built on the nixpkgs services.homebridge module (homebridge + config-ui-x
# under one hb-service unit). This file adds:
#   - declarative plugins: Nix-built, hash-pinned packages symlinked into the
#     plugin directory on every start (homelab.homebridge.plugins)
#   - LAN-only firewall rules (no allowedTCPPorts, which would open the ports
#     on every interface, tailnet included) and HAP/mDNS bound to bond0 only
#   - the Tuya cloud platform for the pet feeder, credentials from sops
{ config, lib, pkgs, inputs, ... }:

let
  cfg = config.homelab.homebridge;
  hb = config.services.homebridge;
  sops-path = builtins.toString inputs.nix-secrets;

  pluginName = p: p.passthru.homebridgePluginName or p.pname;

  tuyaPlatform = pkgs.callPackage ./plugins/tuya-platform.nix { };
  hubspacePlatform = pkgs.callPackage ./plugins/hubspace-platform.nix { };

  # HAP child bridges (plugins run with "_bridge") take ports from this range.
  childBridgePorts = { start = 52100; end = 52149; };
  # @homebridge/camera-utils reservePorts -> pick-port defaults: the UDP ports
  # HomeKit sends RTCP/return audio to during a live camera stream.
  cameraReturnPorts = { start = 10000; end = 20000; };

  tuyaSecretPath = config.sops.secrets."homebridge-tuya-options".path;
in
{
  imports = [ ./sso.nix ];

  options.homelab.homebridge = {
    enable = lib.mkEnableOption "Homebridge (HomeKit bridge), reachable from the LAN only";

    lanCidr = lib.mkOption {
      type = lib.types.str;
      default = "192.168.5.0/24";
      description = "IPv4 source range allowed to reach the UI, HAP and mDNS.";
    };

    interface = lib.mkOption {
      type = lib.types.str;
      default = "bond0";
      description = "Interface HAP and mDNS advertise and listen on.";
    };

    plugins = lib.mkOption {
      type = lib.types.listOf lib.types.package;
      default = [ ];
      description = ''
        Plugin packages (an npm package installed under lib/node_modules/<name>).
        The npm name comes from passthru.homebridgePluginName, else pname.
        Plugins installed from the UI still work but are not managed here.
      '';
    };

    hubspace = {
      enable = lib.mkEnableOption "the Hubspace cloud platform (homebridge-hubspace-platform)";
    };

    tuya = {
      enable = lib.mkEnableOption "the Tuya cloud platform (@0x5e/homebridge-tuya-platform)";
      secretConfigured = lib.mkOption {
        type = lib.types.bool;
        default = false;
        description = ''
          Set true once nix-secrets secrets/homebridge.yaml holds
          `tuya-options` (a JSON object merged into the platform's "options":
          accessId, accessKey, username, password, countryCode, endpoint).
          Until then the platform is configured without credentials and logs
          a login error.
        '';
      };
    };
  };

  config = lib.mkIf cfg.enable (lib.mkMerge [
    {
      services.homebridge = {
        enable = true;
        # Never: it opens the ports on every interface.
        openFirewall = false;

        settings = {
          bridge = {
            name = "Ace Homebridge";
            port = 51826;
            # Only replaces the nixpkgs placeholder on first start; changing
            # either after pairing means re-adding the bridge in the Home app.
            username = "0E:B0:79:D7:97:73";
            pin = "196-01-350";
            # HAP server and mDNS advertisement on the LAN interface only
            # (not tailscale0, podman bridges or virbr1).
            bind = [ cfg.interface ];
          };
          ports = childBridgePorts;
        };

        uiSettings = {
          port = 8581;
          # Own form login; sso.nix replaces it with Keycloak (auth "none").
          auth = "form";
          theme = "auto";
        };
      };

      homelab.homebridge.plugins =
        lib.optional cfg.hubspace.enable hubspacePlatform
        ++ lib.optional cfg.tuya.enable tuyaPlatform;

      systemd.services.homebridge = {
        # The nixpkgs module turns on the UI's web terminal, a shell as the
        # homebridge user (who has passwordless sudo for shutdown/reboot).
        environment.HOMEBRIDGE_CONFIG_UI_TERMINAL = lib.mkForce "0";

        # camera streaming (Tuya "sp" devices). Nixpkgs ffmpeg has no
        # libfdk_aac, so live video works but camera audio may not.
        path = [ pkgs.ffmpeg-headless ];

        # Runs as root after the nixpkgs preStart has written config.json.
        preStart = lib.mkAfter (''
          # Declarative plugins: drop links into the store from earlier
          # generations, then link the current set.
          find "${hb.pluginPath}" -mindepth 1 -maxdepth 2 -type l -lname '/nix/store/*' -delete
          ${lib.concatMapStrings (p: let n = pluginName p; in ''
            install -d -m 755 -o ${hb.user} -g ${hb.group} "$(dirname "${hb.pluginPath}/${n}")"
            ln -sfn "${p}/lib/node_modules/${n}" "${hb.pluginPath}/${n}"
          '') cfg.plugins}
        ''
        + lib.optionalString (cfg.tuya.enable && cfg.tuya.secretConfigured) ''
          # Tuya credentials -> TuyaPlatform.options (kept out of the store).
          ${pkgs.jq}/bin/jq --slurpfile s "${tuyaSecretPath}" \
            '(.platforms[] | select(.platform == "TuyaPlatform") | .options) |= ((. // {}) * $s[0])' \
            "${hb.userStoragePath}/config.json" > "${hb.userStoragePath}/config.json.tmp"
          install -m 600 -o ${hb.user} -g ${hb.group} "${hb.userStoragePath}/config.json.tmp" "${hb.userStoragePath}/config.json"
          rm "${hb.userStoragePath}/config.json.tmp"
        '');
      };

      # LAN sources only. IPv6 stays closed (nixos-fw default drop); mDNS and
      # HAP over IPv4 are enough for iOS and home hubs on the flat LAN.
      networking.firewall.extraCommands = lib.mkAfter ''
      ${lib.optionalString (!cfg.sso.enable) "iptables -A nixos-fw -p tcp -s ${cfg.lanCidr} --dport ${toString hb.uiSettings.port} -j nixos-fw-accept"}
        iptables -A nixos-fw -p tcp -s ${cfg.lanCidr} --dport ${toString hb.settings.bridge.port} -j nixos-fw-accept
        iptables -A nixos-fw -p tcp -s ${cfg.lanCidr} --dport ${toString childBridgePorts.start}:${toString childBridgePorts.end} -j nixos-fw-accept
        iptables -A nixos-fw -p udp -s ${cfg.lanCidr} --dport 5353 -j nixos-fw-accept
        iptables -A nixos-fw -p udp -s ${cfg.lanCidr} --dport ${toString cameraReturnPorts.start}:${toString cameraReturnPorts.end} -j nixos-fw-accept
      '';
    }

    (lib.mkIf cfg.tuya.enable {
      services.homebridge.settings.platforms = [{
        platform = "TuyaPlatform";
        name = "Tuya";
        options = {
          # "Smart Home" project: log in with the Smart Life app account.
          projectType = "2";
          appSchema = "smartlife";
        };
      }];
    })

    (lib.mkIf (cfg.tuya.enable && cfg.tuya.secretConfigured) {
      sops.secrets."homebridge-tuya-options" = {
        sopsFile = "${sops-path}/secrets/homebridge.yaml";
        key = "tuya-options";
        restartUnits = [ "homebridge.service" ];
      };
    })
  ]);
}
