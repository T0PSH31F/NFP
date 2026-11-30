# layers/nixos/overlays.nix
# Purpose:
# - Apply all overlays via nixpkgs.overlays for NixOS module evaluation.
# - This is the SINGLE source of truth for overlays.
# - flake.nix pkgsForSystem and perSystem must NOT apply overlays
#   to avoid double-application which changes derivation hashes.

{
  inputs,
  ...
}:

let
  # Load overlays from the modular structure
  customOverlay = import ../../80-lib/82-overlays/custom-packages.nix;
in
{
  nixpkgs.overlays = [
    inputs.camoufox-nix.overlays.default
    customOverlay
  ];
}
