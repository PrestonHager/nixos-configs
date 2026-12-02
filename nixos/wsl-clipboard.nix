# `wslclip` for WSL hosts: copy stdin to the Windows clipboard, or print it
# with `-g`. vis-clipboard(1) looks for this command name, which lets vis's
# "+ register (and the prestonh visrc clipboard mappings) reach Windows.
# wslclip isn't in nixpkgs, so this is a small PowerShell wrapper instead.
{ config, pkgs, ... }:

let
  powershell =
    "${config.wsl.wslConf.automount.root}/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe";
  wslclip = pkgs.writeShellApplication {
    name = "wslclip";
    runtimeInputs = [ pkgs.coreutils ];
    text = ''
      ps() { "${powershell}" -NoProfile -NonInteractive -Command "$1"; }
      case "''${1:-}" in
        -g|--get)
          ps '[Console]::OutputEncoding=[Text.Encoding]::UTF8; [Console]::Out.Write((Get-Clipboard -Raw))' \
            | tr -d '\r'
          ;;
        "")
          ps '[Console]::InputEncoding=[Text.Encoding]::UTF8; Set-Clipboard -Value ([Console]::In.ReadToEnd())'
          ;;
        *)
          echo "usage: wslclip [-g]   (copy stdin, or -g to print the clipboard)" >&2
          exit 2
          ;;
      esac
    '';
  };
in
{
  environment.systemPackages = [ wslclip ];
}
