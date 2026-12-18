# Tier: 75-mcp
# Module: phone-mcp.nix
# Purpose: Chopper (Google Pixel 10 Pro XL) permanent Tailnet/Termux/Shizuku MCP bridge & setup tools.
# Option Path: layers.layer-75.mcp.phone-mcp
# Enabling Host Tags: ai-agent, desktop, workstation
# RAM Footprint: light (<50MB)
{
  config,
  lib,
  pkgs,
  ...
}:
with lib;
let
  cfg = config.layers.layer-75.mcp.phone-mcp;
  user = config.layers.meta.primaryUser or "t0psh31f";
  isDesktop = elem "desktop" (config.machine.tags or [ ]);
  chopperAddr =
    config.layers.meta.fleetAddresses.chopper
      or "chopper.${config.layers.meta.tailnetDomain or "nfp.nix"}";
  effectiveTokenFile =
    if cfg.tokenFile != null then
      cfg.tokenFile
    else
      config.clan.core.vars.generators.chopper-bridge.files."api-token".path;
in
{
  options.layers.layer-75.mcp.phone-mcp = {
    enable = mkOption {
      type = types.bool;
      default = isDesktop && (config.layers.layer-75.mcp.enable or false);
      description = "Enable NFP Chopper phone MCP bridge and shared Clan token.";
    };

    host = mkOption {
      type = types.str;
      default = chopperAddr;
      description = "Tailnet IP/DNS of Chopper (Google Pixel 10 Pro XL) (sourced from fleetAddresses.chopper).";
    };

    port = mkOption {
      type = types.port;
      default = 8000;
      description = "Termux HTTP bridge port on Chopper.";
    };

    adbPort = mkOption {
      type = types.port;
      default = 5555;
      description = "Optional wireless ADB fallback port on Chopper.";
    };

    tokenFile = mkOption {
      type = types.nullOr types.str;
      default = null;
      description = "Optional override path to the shared bearer token authenticating Chopper bridge requests.";
    };
  };

  config = mkIf cfg.enable {
    clan.core.vars.generators.chopper-bridge = {
      share = true;
      files."api-token" = {
        secret = true;
        owner = user;
        group = "users";
        mode = "0400";
      };
      script = ''
        ${pkgs.openssl}/bin/openssl rand -hex 32 | tr -d '\n' > "$out/api-token"
      '';
    };

    environment.systemPackages = [
      (pkgs.writeShellScriptBin "chopper-bridge-push" ''
        set -euo pipefail
        TOKEN_FILE="${effectiveTokenFile}"
        if [ ! -r "$TOKEN_FILE" ]; then
          TOKEN_FILE="$HOME/.config/nfp/chopper-bridge.token"
        fi
        if [ ! -r "$TOKEN_FILE" ]; then
          echo "No token found at ${effectiveTokenFile} or $TOKEN_FILE." >&2
          echo "Run 'clan vars generate' first, or create $TOKEN_FILE." >&2
          exit 1
        fi
        PHONE_HOST="''${1:-${cfg.host}}"
        SSH_PORT="''${2:-8022}"

        echo "Pushing Chopper bridge files to $PHONE_HOST (SSH port $SSH_PORT)..."
        ${pkgs.openssh}/bin/ssh -p "$SSH_PORT" "$PHONE_HOST" "mkdir -p ~/nfp-chopper-setup ~/.config/nfp"
        ${pkgs.openssh}/bin/scp -P "$SSH_PORT" \
          ${./chopper_bridge.py} \
          ${./setup-chopper-termux.sh} \
          "$PHONE_HOST:~/nfp-chopper-setup/"
        umask 077
        tr -d '\r\n' < "$TOKEN_FILE" | ${pkgs.openssh}/bin/ssh -p "$SSH_PORT" "$PHONE_HOST" \
          "umask 077 && cat > ~/.config/nfp/chopper-bridge.token && bash ~/nfp-chopper-setup/setup-chopper-termux.sh"
      '')
      (pkgs.writeShellScriptBin "chopper-bridge-token" ''
        set -euo pipefail
        if [ -r "${effectiveTokenFile}" ]; then
          cat "${effectiveTokenFile}"
          echo ""
        else
          echo "Token not deployed yet at ${effectiveTokenFile}. Run 'clan vars generate' and 'clan machines update'." >&2
          exit 1
        fi
      '')
      (pkgs.writeShellScriptBin "chopper-bridge-check" ''
        set -euo pipefail
        TOKEN_FILE="${effectiveTokenFile}"
        if [ ! -r "$TOKEN_FILE" ]; then
          TOKEN_FILE="$HOME/.config/nfp/chopper-bridge.token"
        fi
        TOKEN="$(tr -d '\r\n' < "$TOKEN_FILE")"
        ${pkgs.curl}/bin/curl -fsS -H "Authorization: Bearer $TOKEN" "http://${cfg.host}:${toString cfg.port}/health"
        echo ""
      '')
    ];
  };
}
