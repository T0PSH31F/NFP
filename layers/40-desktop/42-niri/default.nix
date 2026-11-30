{
  lib,
  ...
}:
{
  # Niri compositor disabled in favor of Umbriel (importing inputs.niri.nixosModules.niri
  # unconditionally validates config.kdl and triggers a local Rust build of niri-25.08).
  # Keep the option declaration so desktop selector profiles continue to evaluate cleanly.
  options.layers.layer-40.desktop.niri = {
    enable = lib.mkEnableOption "Niri WM (commented out — Umbriel is used instead)";
  };
}
