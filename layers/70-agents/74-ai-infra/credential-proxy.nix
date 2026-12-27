# Tier: 74-ai-infra
# Module: credential-proxy.nix
# Purpose: Host-Side Credential Injection Proxy & Default-Deny Outbound Egress Gate.
#          Swaps __CRED_*__ placeholders inside sandbox requests for real secrets ONLY
#          on explicitly allowlisted outbound hosts; denies all other egress (HTTP 403).
# Option Path: layers.layer-74.ai-infra.credential-proxy
# Enabling Host: luffy (control plane), optional on sanji
# RAM Footprint: minimal (<50MB)
{
  config,
  lib,
  pkgs,
  ...
}:
let
  cfg = config.layers.layer-74.ai-infra.credential-proxy;
  luffyHost = config.layers.meta.fleetAddresses.luffy or "luffy.nfp.nix";

  policyFile = pkgs.writeText "agent-cred-proxy-policy.json" (
    builtins.toJSON {
      allowed_hosts = cfg.allowedHosts;
      inherit (cfg) credentials;
    }
  );
in
{
  options.layers.layer-74.ai-infra.credential-proxy = {
    enable = lib.mkEnableOption "Host-Side Credential Injection Proxy & Default-Deny Egress Gate";

    host = lib.mkOption {
      type = lib.types.str;
      default = "127.0.0.1";
      description = "Loopback bind address for host-side credential proxy";
    };

    port = lib.mkOption {
      type = lib.types.port;
      default = 8115;
      description = "HTTP/CONNECT proxy listen port";
    };

    allowedHosts = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      default = [
        "127.0.0.1"
        luffyHost
        "api.github.com"
        "github.com"
        "registry.npmjs.org"
        "pypi.org"
        "files.pythonhosted.org"
        "cache.nixos.org"
        "cache.numtide.com"
      ];
      description = "Explicit outbound destination host allowlist (default-deny for all others)";
    };

    credentials = lib.mkOption {
      type = lib.types.attrsOf (
        lib.types.submodule {
          options = {
            allowed_hosts = lib.mkOption {
              type = lib.types.listOf lib.types.str;
              description = "Hosts authorized to receive this injected credential";
            };
            secret_file = lib.mkOption {
              type = lib.types.nullOr lib.types.str;
              default = null;
              description = "Host tmpfs secret file path (e.g. /run/secrets/...)";
            };
            env_var = lib.mkOption {
              type = lib.types.nullOr lib.types.str;
              default = null;
              description = "Optional environment variable name holding the real secret";
            };
          };
        }
      );
      default = {
        __CRED_LLM__ = {
          allowed_hosts = [
            "127.0.0.1"
            luffyHost
          ];
          env_var = "LITELLM_MASTER_KEY";
        };
      };
      description = "Map of __CRED_*__ placeholder tokens to host-side secret sources and host allowlists";
    };

    environmentFiles = lib.mkOption {
      type = lib.types.listOf lib.types.path;
      default = [ ];
      description = "Optional tmpfs EnvironmentFiles providing env_var secrets to the host proxy";
    };
  };

  config = lib.mkIf cfg.enable {
    users.users.agent-cred-proxy = {
      isSystemUser = true;
      group = "agent-cred-proxy";
    };
    users.groups.agent-cred-proxy = { };

    environment.etc."agent-cred-proxy/policy.json".source = policyFile;

    systemd.services.agent-credential-proxy = {
      description = "NFP Host-Side Credential Injection Proxy & Default-Deny Egress Gate";
      after = [ "network.target" ];
      wantedBy = [ "multi-user.target" ];
      environment = {
        CRED_PROXY_HOST = cfg.host;
        CRED_PROXY_PORT = toString cfg.port;
        CRED_PROXY_POLICY = "/etc/agent-cred-proxy/policy.json";
      };
      serviceConfig = {
        Type = "simple";
        User = "agent-cred-proxy";
        Group = "agent-cred-proxy";
        EnvironmentFile = cfg.environmentFiles;
        ExecStart = "${pkgs.python3}/bin/python3 ${./credential-proxy.py}";
        Restart = "always";
        RestartSec = 3;
        NoNewPrivileges = true;
        PrivateTmp = true;
        ProtectSystem = "strict";
        ProtectHome = true;
      };
    };
  };
}
