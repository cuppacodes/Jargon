{
  description = "Jargon: offline voice dictation";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs =
    { self, nixpkgs }:
    let
      systems = [
        "x86_64-linux"
        "aarch64-linux"
      ];
      forAllSystems = f: nixpkgs.lib.genAttrs systems (system: f nixpkgs.legacyPackages.${system});
    in
    {
      packages = forAllSystems (pkgs: rec {
        jargon = pkgs.callPackage ./nix/package.nix { };
        models = pkgs.callPackage ./nix/models.nix { };
        default = jargon;
      });

      homeManagerModules.default = import ./nix/home-manager.nix self;

      devShells = forAllSystems (pkgs: {
        default = pkgs.mkShell {
          packages = with pkgs; [
            uv
            python3
            wl-clipboard
          ];
          # Let pip-installed sounddevice find PortAudio.
          LD_LIBRARY_PATH = pkgs.lib.makeLibraryPath [ pkgs.portaudio ];
        };
      });

      formatter = forAllSystems (pkgs: pkgs.nixfmt-rfc-style);
    };
}
