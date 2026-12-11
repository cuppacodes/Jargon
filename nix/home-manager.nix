# Home Manager module: runs `jargon daemon` as a systemd user service.
self:
{
  config,
  lib,
  pkgs,
  ...
}:

let
  cfg = config.services.jargon;
  system = pkgs.stdenv.hostPlatform.system;
  toml = pkgs.formats.toml { };
in
{
  options.services.jargon = {
    enable = lib.mkEnableOption "Jargon offline voice dictation";

    package = lib.mkOption {
      type = lib.types.package;
      default = self.packages.${system}.jargon;
      description = "The jargon package to use.";
    };

    models = lib.mkOption {
      type = lib.types.package;
      default = self.packages.${system}.models;
      description = "Directory of pinned speech models (JARGON_MODELS_DIR).";
    };

    startAtLogin = lib.mkOption {
      type = lib.types.bool;
      default = false;
      description = "Start `jargon daemon` when you log in. Otherwise: systemctl --user start jargon.";
    };

    settings = lib.mkOption {
      inherit (toml) type;
      default = { };
      example = {
        output = "type";
        idle_unload_minutes = 5;
      };
      description = "Written to ~/.config/jargon/config.toml. See the README for keys.";
    };
  };

  config = lib.mkIf cfg.enable {
    home.packages = [ cfg.package ];

    xdg.configFile."jargon/config.toml" = lib.mkIf (cfg.settings != { }) {
      source = toml.generate "jargon-config.toml" cfg.settings;
    };

    systemd.user.services.jargon = {
      Unit = {
        Description = "Jargon voice dictation";
        After = [ "graphical-session.target" ];
        PartOf = [ "graphical-session.target" ];
      };
      Service = {
        ExecStart = "${lib.getExe cfg.package} daemon";
        Environment = [ "JARGON_MODELS_DIR=${cfg.models}" ];
        Restart = "on-failure";
      };
      Install = lib.mkIf cfg.startAtLogin { WantedBy = [ "graphical-session.target" ]; };
    };
  };
}
