{
  description = "System Flake";
  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixpkgs-unstable";
    nix-darwin.url = "github:LnL7/nix-darwin/master";
    nix-darwin.inputs.nixpkgs.follows = "nixpkgs";
    nix-homebrew.url = "github:zhaofengli-wip/nix-homebrew";
  };
  outputs = inputs@{ self, nix-darwin, nixpkgs, nix-homebrew }:
  let
    configuration = { pkgs, config, ... }: {
      # List packages installed in system profile. To search by name, run:
      # $ nix-env -qaP | grep wget
      environment.systemPackages =
        [
          pkgs.clang
          pkgs.cmake
          pkgs.devbox
          pkgs.docker
          pkgs.fzf
          pkgs.glfw
          pkgs.go
          pkgs.jq
          pkgs.kind
          pkgs.lazydocker
          pkgs.lazygit
          pkgs.lua
          pkgs.lua54Packages.luarocks
          pkgs.mkalias
          pkgs.neovim
          pkgs.nodejs_24
          pkgs.packer
          pkgs.pkg-config
          pkgs.ripgrep
          pkgs.stow
          pkgs.terraform
          pkgs.tmux
          pkgs.vim
          pkgs.vscode
          pkgs.zellij
          pkgs.zig
          pkgs.cargo
        ];
      homebrew = {
          enable = true;
          brews = [
            "btop"
            "gh"
            "mas"
            "opencode"
            "sdl2"
            "sdl2_gfx"
            "sdl2_image"
            "sdl2_mixer"
            "sdl2_net"
            "sdl2_ttf"
            "zoxide"
	        "odin"
            "golangci-lint"
          ];
          taps = [
            "sst/tap"
          ];
          casks = [
            "blender"
            "ghostty"
            "obsidian"
          ];
          onActivation.cleanup = "zap";
          onActivation.autoUpdate = true;
          onActivation.upgrade = true;
      };
      # services.nix-daemon.enable = true;
      # Necessary for using flakes on this system.
      nix.settings.experimental-features = "nix-command flakes";
      programs.zsh.enable = true;
      system.configurationRevision = self.rev or self.dirtyRev or null;
      system.stateVersion = 5;
      system.primaryUser = "mcfalljb";
      nixpkgs.hostPlatform = "aarch64-darwin";
      nixpkgs.config.allowUnfree = true;
      nix.settings = {
        trusted-users = [ "@admin" "mcfalljb" ];
      };
    };
  in
  {
    # Build darwin flake using:
    # $ darwin-rebuild build --flake .#mcfalljb
    darwinConfigurations."mcfalljb" = nix-darwin.lib.darwinSystem {
      system = "aarch64-darwin";
      modules = [
      configuration
      nix-homebrew.darwinModules.nix-homebrew
      {
       nix-homebrew = {
         enable = true;
         enableRosetta = true;
         user = "mcfalljb";
         autoMigrate = true;
        };
       }
     ];

    };
    darwinPackages = self.darwinConfigurations."mcfalljb".pkgs;
  };
}
