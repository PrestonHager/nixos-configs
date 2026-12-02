{ config, pkgs, ... }:

# vis (https://github.com/martanne/vis), configured to feel like the Neovim
# setup in ./neovim.nix. The binary is also in the shared base module
# (nixos/default.nix) so SSO-only servers have it too; this file adds the
# prestonh config and plugins. Tutorial: docs/vis.md.
let
  # Plugins from the vis wiki "Plugins" page, pinned by rev.
  vis-fzf-open = pkgs.fetchgit {
    url = "https://codefloe.com/mcepl/vis-fzf-open.git";
    rev = "f0a8955e61acb934787588d8bec370306f0ab2e5";
    hash = "sha256-V0CALM1oPBZn1f3B/VWtN0xy02vp/e3b+dsxkZtObjM=";
  };
in
{
  home.packages = [ pkgs.vis ];

  xdg.configFile = {
    "vis/visrc.lua".source = ./vis/visrc.lua;
    # Store paths visrc.lua needs, so it doesn't depend on $PATH.
    "vis/nix-paths.lua".text = ''
      return {
        fzf = "${pkgs.fzf}/bin/fzf",
        fmt = "${pkgs.coreutils}/bin/fmt",
      }
    '';
    "vis/plugins/vis-fzf-open".source = vis-fzf-open;
  };
}
