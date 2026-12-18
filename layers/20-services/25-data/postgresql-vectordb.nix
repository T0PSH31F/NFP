{
  config,
  lib,
  pkgs,
  ...
}:
with lib;
let
  cfg = config.services.ai-services.postgresql;
in
{
  options.services.ai-services.postgresql = {
    enable = mkEnableOption "PostgreSQL with pgvector and lantern extensions";

    port = mkOption {
      type = types.int;
      default = 5432;
      description = "PostgreSQL port";
    };
  };

  config = mkIf cfg.enable {
    services.postgresql = {
      enable = true;
      package = pkgs.postgresql_16;
      settings.port = cfg.port;
      enableTCPIP = true;

      extensions = with pkgs.postgresql_16.pkgs; [
        pgvector
        lantern
      ];

      settings = {
        shared_preload_libraries = [ "vector" ];
        max_connections = 100;
        shared_buffers = "256MB";
      };

      authentication = pkgs.lib.mkOverride 10 ''
        # TYPE  DATABASE        USER            ADDRESS                 METHOD
        # local unix-socket connections (postgres OS user only)
        local   all             all                                     peer
        # scram-sha-256 for langfuse on its dedicated Podman subnet
        host    langfuse        langfuse        10.90.0.0/24            scram-sha-256
        # trusted loopback TCP connections for local host-bound agent databases
        host    paperclip       all             127.0.0.1/32            trust
        host    paperclip       all             ::1/128                 trust
        host    polyfloor       all             127.0.0.1/32            trust
        host    polyfloor       all             ::1/128                 trust
        host    brain_db        brain_user      127.0.0.1/32            trust
        host    brain_db        brain_user      ::1/128                 trust
        # honcho-api container reaches host Postgres via the Podman bridge gateway with password auth
        host    honcho          honcho          10.88.0.0/16            scram-sha-256
        host    honcho          honcho          10.89.0.0/16            scram-sha-256
        # scram-sha-256 for loopback and Podman bridge TCP connections (services using a password)
        host    all             all             127.0.0.1/32            scram-sha-256
        host    all             all             ::1/128                 scram-sha-256
        host    all             all             10.88.0.0/14            scram-sha-256
      '';

      ensureDatabases = [
        "ai"
        "vectordb"
      ];
      ensureUsers = [
        {
          name = "ai";
          ensureDBOwnership = true;
        }
      ];
    };

    systemd.services.postgresql-extensions = {
      description = "Ensure Postgres extensions for vectordb";
      wantedBy = [ "multi-user.target" ];
      after = [ "postgresql.service" ];
      requires = [ "postgresql.service" ];
      serviceConfig = {
        User = "postgres";
        Type = "oneshot";
        RemainAfterExit = true;
        ExecStart = pkgs.writeShellScript "setup-pg-extensions" ''
          until ${config.services.postgresql.package}/bin/pg_isready -q; do
            sleep 1
          done
          echo "Creating extensions in vectordb..."
          ${config.services.postgresql.package}/bin/psql -d vectordb -c "CREATE EXTENSION IF NOT EXISTS vector;"
          ${config.services.postgresql.package}/bin/psql -d vectordb -c "CREATE EXTENSION IF NOT EXISTS lantern;"
        '';
      };
    };

    networking.firewall.interfaces."podman0".allowedTCPPorts = [ cfg.port ];
    networking.firewall.interfaces."podman1".allowedTCPPorts = [ cfg.port ];
  };
}
