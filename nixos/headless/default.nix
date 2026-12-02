{ config, pkgs, ... }:

{
  imports = [
    ../monitoring
    # Containers submodule
    ../containers
    ../caddy
    # Virt-manager
    # see https://nixos.wiki/wiki/Virt-manager for more
    ../virt-manager.nix
    # Wireguard server
    ../wireguard.nix
  ];


  # Enable SSH with keys only
  services.openssh = {
    enable = true;
    settings = {
      PasswordAuthentication = false;
      KbdInteractiveAuthentication = false;
      MaxAuthTries = 24;
      # Only enable if absolutely needed
      # PermitRootLogin = true;
    };
  };
}
