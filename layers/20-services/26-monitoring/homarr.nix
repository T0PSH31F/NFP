# layers/20-services/26-monitoring/homarr.nix
# Homarr Fleet Dashboard — Contract-Driven Declarative Service & Widget Sync
{
  config,
  lib,
  pkgs,
  ...
}@args:

with lib;

let
  inputs = args.inputs or { };
  cfg = config.layers.layer-20.services.config.homarr;
  baseDomain = cfg.baseDomain;
  localHost = config.networking.hostName;

  localContractServices = filterAttrs (_id: svc: svc.enable && svc.homepage.enable) (
    config.nfp.services or { }
  );

  remoteFleetConfigs =
    if (inputs ? self && inputs.self ? nixosConfigurations) then
      filterAttrs (name: _cfg: name != localHost) inputs.self.nixosConfigurations
    else
      { };

  remoteContractServices = foldl' (
    acc: remoteName:
    let
      remoteCfg = remoteFleetConfigs.${remoteName}.config;
      remoteServices = filterAttrs (_id: svc: svc.enable && svc.homepage.enable) (
        remoteCfg.nfp.services or { }
      );
    in
    acc
    // (mapAttrs' (
      id: svc:
      let
        key = if (hasAttr id localContractServices || hasAttr id acc) then "${id}@${remoteName}" else id;
      in
      nameValuePair key svc
    ) remoteServices)
  ) { } (attrNames remoteFleetConfigs);

  enabledContractServices = localContractServices // remoteContractServices;

  exportedServices = sort (a: b: if a.order != b.order then a.order < b.order else a.name < b.name) (
    mapAttrsToList (
      id: svc:
      let
        targetHost = svc.host;
        tailnetHost = "${targetHost}.${baseDomain}";
        url =
          if svc.homepage ? dashboardUrl && svc.homepage.dashboardUrl != null then
            svc.homepage.dashboardUrl
          else
            "http://${tailnetHost}:${toString svc.port}";
        pingUrl =
          if hasPrefix "https://" url then
            url
          else
            let
              pingHost = if svc.bind == "127.0.0.1" then tailnetHost else tailnetHost;
            in
            "http://${pingHost}:${toString svc.port}${svc.healthcheck.path}";
        displayTitle =
          if targetHost != localHost && !(hasInfix targetHost svc.homepage.title) then
            "${svc.homepage.title} (${targetHost})"
          else
            svc.homepage.title;
      in
      {
        inherit id url pingUrl;
        name = displayTitle;
        host = targetHost;
        category = svc.homepage.category;
        order = svc.homepage.order;
        subtitle = svc.homepage.subtitle;
        icon = svc.homepage.icon;
        port = svc.port;
      }
    ) enabledContractServices
  );

  servicesJsonFile = pkgs.writeText "homarr-nfp-services.json" (builtins.toJSON exportedServices);

  syncConfigFile = pkgs.writeText "homarr-sync-config.json" (
    builtins.toJSON {
      dbPath = "${cfg.dataDir}/db/db.sqlite";
      port = cfg.port;
      boardName = cfg.boardName;
      boardTitle = cfg.boardTitle;
      weatherLocation = cfg.weatherLocation;
      mountDockerSocket = cfg.mountDockerSocket;
      servicesFile = "/etc/homarr/nfp-services.json";
      baseDomain = cfg.baseDomain;
      localHost = localHost;
      primaryUrl =
        if cfg.domain != null then
          "https://${cfg.domain}"
        else
          "http://${localHost}.${baseDomain}:${toString cfg.port}";
    }
  );

  homarrSyncScript = pkgs.writeShellApplication {
    name = "homarr-sync";
    runtimeInputs = [ pkgs.python3 ];
    text = ''
      exec ${pkgs.python3}/bin/python3 ${./homarr-sync.py} "$@"
    '';
  };
in
{
  options.layers.layer-20.services.config.homarr = {
    enable = mkEnableOption "Homarr — NFP Fleet Dashboard & App Hub";

    port = mkOption {
      type = types.port;
      default = 7575;
      description = "Host port for Homarr web UI.";
    };

    image = mkOption {
      type = types.str;
      default = "ghcr.io/homarr-labs/homarr:latest";
      description = "Homarr container image.";
    };

    dataDir = mkOption {
      type = types.str;
      default = "/var/lib/homarr";
      description = "Persistent /appdata directory for Homarr SQLite database and caches.";
    };

    baseDomain = mkOption {
      type = types.str;
      default = config.layers.meta.tailnetDomain or "nfp.nix";
      description = "Tailnet DNS suffix used when deriving internal service links.";
    };

    domain = mkOption {
      type = types.nullOr types.str;
      default = "homarr.lovelain.lol";
      description = "Optional HTTPS domain served through Caddy when caddy-server is enabled.";
    };

    openFirewall = mkOption {
      type = types.bool;
      default = false;
      description = "Whether to expose Homarr port on all interfaces (Tailscale is always permitted).";
    };

    mountDockerSocket = mkOption {
      type = types.bool;
      default = true;
      description = "Mount /var/run/docker.sock read-only so Homarr's Container widget displays live Podman containers.";
    };

    boardName = mkOption {
      type = types.str;
      default = "NFP";
      description = "URL-safe Homarr board name slug.";
    };

    boardTitle = mkOption {
      type = types.str;
      default = "NFP Fleet";
      description = "Display title and branding name shown in Homarr header.";
    };

    weatherLocation = {
      name = mkOption {
        type = types.str;
        default = "Home Base";
        description = "City label for Homarr's Weather widget.";
      };
      latitude = mkOption {
        type = types.float;
        default = 37.7749;
        description = "Latitude for Homarr's Weather widget.";
      };
      longitude = mkOption {
        type = types.float;
        default = -122.4194;
        description = "Longitude for Homarr's Weather widget.";
      };
    };

    environmentFile = mkOption {
      type = types.nullOr types.path;
      default = null;
      description = "Optional extra EnvironmentFile for OIDC / SSO overrides.";
    };
  };

  config = mkIf cfg.enable (mkMerge [
    {
      nfp.services.homarr = {
        enable = true;
        host = localHost;
        bind = "0.0.0.0";
        inherit (cfg) port;
        tailnetName = "homarr";
        tls = "headscale";
        healthcheck = {
          enable = true;
          path = "/";
          expectedStatus = [
            200
            302
            307
          ];
        };
        homepage = {
          enable = true;
          category = "luffy";
          order = 2;
          title = "Homarr Fleet";
          subtitle = "Unified Homelab Dashboard";
          icon = "homarr";
          dashboardUrl = if cfg.domain != null then "https://${cfg.domain}" else null;
          metric = {
            mode = "health-only";
          };
        };
      };

      clan.core.vars.generators.homarr = {
        files."homarr.env" = {
          secret = true;
        };
        script = ''
          SECRET=$(${pkgs.openssl}/bin/openssl rand -hex 32)
          echo "SECRET_ENCRYPTION_KEY=$SECRET" > "$out/homarr.env"
        '';
      };

      systemd.tmpfiles.rules = [
        "d ${cfg.dataDir} 0755 root root - -"
      ];

      environment.etc."homarr/nfp-services.json".source = servicesJsonFile;
      environment.etc."homarr/sync-config.json".source = syncConfigFile;

      environment.systemPackages = [ homarrSyncScript ];

      virtualisation.oci-containers.containers.homarr = {
        image = cfg.image;
        ports = [ "0.0.0.0:${toString cfg.port}:7575" ];
        volumes = [
          "${cfg.dataDir}:/appdata"
        ]
        ++ lib.optional cfg.mountDockerSocket "/var/run/docker.sock:/var/run/docker.sock";
        environment = {
          TZ = config.time.timeZone or "UTC";
          DB_DIALECT = "sqlite";
          DB_DRIVER = "better-sqlite3";
          DB_URL = "/appdata/db/db.sqlite";
          NO_EXTERNAL_CONNECTION = "false";
          DISABLE_ANALYTICS = "true";
        };
        environmentFiles = [
          config.clan.core.vars.generators.homarr.files."homarr.env".path
        ]
        ++ lib.optional (cfg.environmentFile != null) cfg.environmentFile;
        extraOptions = [
          "--add-host=host.containers.internal:host-gateway"
        ];
      };

      systemd.services.homarr-nfp-sync = {
        description = "Synchronize NFP fleet services and widgets into Homarr";
        after = [ "podman-homarr.service" ];
        requires = [ "podman-homarr.service" ];
        wantedBy = [ "multi-user.target" ];
        restartTriggers = [
          servicesJsonFile
          syncConfigFile
          homarrSyncScript
        ];
        serviceConfig = {
          Type = "oneshot";
          RemainAfterExit = true;
          ExecStart = "${homarrSyncScript}/bin/homarr-sync";
        };
      };

      networking.firewall = {
        interfaces.tailscale0.allowedTCPPorts = [ cfg.port ];
        allowedTCPPorts = lib.mkIf cfg.openFirewall [ cfg.port ];
      };
    }

    (mkIf (config.services.caddy-server.enable && cfg.domain != null) {
      services.caddy-server.virtualHosts.${cfg.domain} = {
        useACMEHost = "lovelain.lol";
        extraConfig = ''
          encode zstd gzip
          header Strict-Transport-Security "max-age=31536000; includeSubDomains"
          reverse_proxy 127.0.0.1:${toString cfg.port}
        '';
      };
    })

    (mkIf config.layers.layer-10.system.config.impermanence.enable {
      environment.persistence."/persist".directories = [
        cfg.dataDir
      ];
    })
  ]);
}
