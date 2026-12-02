{
  description = "Nixos config flake";

  inputs = {
    nixpkgs.url = "github:nixos/nixpkgs/nixos-unstable";

    home-manager = {
      url = "github:nix-community/home-manager";
      inputs.nixpkgs.follows = "nixpkgs";
    };

    tree-sitter-parsers = {
      url = "github:ratson/nix-treesitter";
      # No nixpkgs follows: its conflake helper fails to evaluate against our nixpkgs lib.
    };

    sops-nix = {
      url = "github:Mic92/sops-nix";
      inputs.nixpkgs.follows = "nixpkgs";
    };

    # Our sops repository so we can host secrets seperately
    nix-secrets = {
      url = "git+ssh://git@github.com/PrestonHager/nixos-secrets.git";
      inputs.nixpkgs.follows = "nixpkgs";
    };

    # Homelab dashboard (private repo). ace builds its image from source,
    # nothing is published (nixos/containers/dashboard.nix).
    homelab-dashboard = {
      url = "git+ssh://git@github.com/PrestonHager/homelab-dashboard.git";
      inputs.nixpkgs.follows = "nixpkgs";
    };

    # Our pterodactyl-wings binary for any node branches
    pterodactyl-wings = {
      url = "github:PrestonHager/pterodactyl-wings-nix-overlay";
      inputs.nixpkgs.follows = "nixpkgs";
    };

    # Blueprint plugins
    pterodactyl-dns-records = {
      url = "github:PrestonHager/pterodactyl-blueprint-dns-records";
      flake = false;
    };
    pterodactyl-port-forward = {
      url = "github:PrestonHager/pterodactyl-blueprint-port-forward";
      flake = false;
    };
    pterodactyl-minecraft-tools = {
      url = "github:PrestonHager/pterodactyl-blueprint-minecraft-tools";
      flake = false;
    };

    # Upstream Blueprint framework (test.panel; tracked for rev pinning)
    blueprint-framework = {
      url = "github:BlueprintFramework/framework";
      flake = false;
    };

    nixos-wsl = {
      url = "github:nix-community/NixOS-WSL";
      inputs.nixpkgs.follows = "nixpkgs";
    };

    disko = {
      url = "github:nix-community/disko";
      inputs.nixpkgs.follows = "nixpkgs";
    };
  };

  outputs = { self, nixpkgs, tree-sitter-parsers, ... }@inputs:
    let
      system = "x86_64-linux";
      docsSite = import ./docs/site/default.nix {
        lib = nixpkgs.lib;
        pkgs = nixpkgs.legacyPackages.${system};
        siteSrc = ./docs/site;
        includesSrc = ./docs;
        bootstrapPubkey = ./docs/bootstrap/ssh-ed25519.pub;
      };
      homepageSite = import ./apps/homepage/default.nix {
        pkgs = nixpkgs.legacyPackages.${system};
      };
    in {
    packages.${system} = let
      pkgs = nixpkgs.legacyPackages.${system};
    in {
      docs = docsSite;
      homepage = homepageSite;
      default = docsSite;
      nextcloud-migrate = import ./scripts/nextcloud-migrate { inherit pkgs; lib = nixpkgs.lib; };
    };

    devShells.${system}.docs-dev = nixpkgs.legacyPackages.${system}.mkShell {
      packages = [
        nixpkgs.legacyPackages.${system}.mdbook
        nixpkgs.legacyPackages.${system}.mdbook-mermaid
      ];
    };

    nixosConfigurations = let
        defaultModules = [
          inputs.home-manager.nixosModules.default
          inputs.sops-nix.nixosModules.sops
        ];
        # Define all node names and system types for node-like hosts
        nodes = {
          crux = ./hosts/pterodactyl-nodes;
          nova = ./hosts/pterodactyl-nodes;
          elara = ./hosts/pterodactyl-nodes;
          zenith = ./hosts/pterodactyl-nodes;
        };
      in {
      # Different configuration are selected by adding #config after the nixos
      # directory. For example `nixos-rebuild switch --flake /etc/nixos#default`
      # By default it uses the current host name
      ph-nixos = nixpkgs.lib.nixosSystem {
        specialArgs = {inherit inputs;};
        modules = defaultModules ++ [
          ./hosts/ph-nixos
        ];
      };
      ph-nixos-wsl = nixpkgs.lib.nixosSystem {
        specialArgs = {inherit inputs;};
        modules = defaultModules ++ [
          ./hosts/ph-nixos-wsl
        ];
      };
      ace = nixpkgs.lib.nixosSystem {
        specialArgs = { inherit inputs docsSite homepageSite; };
        modules = defaultModules ++ [
          ./hosts/ace
        ];
      };
      # Coolify deploy/build server (PowerEdge R410), not a Wings node.
      mars = nixpkgs.lib.nixosSystem {
        specialArgs = { inherit inputs; };
        modules = defaultModules ++ [
          ./hosts/mars
        ];
      };
    } // builtins.mapAttrs (name: value: nixpkgs.lib.nixosSystem {
      specialArgs = {inherit inputs;};
      modules = defaultModules ++ [
        value
        {
          networking.hostName = "${name}";
        }
      ]
      # Import a host specific configuration if the file exists
      ++ nixpkgs.lib.optional (builtins.pathExists (./hosts/${name})) (import ./hosts/${name});
    }) nodes;
  };
}
