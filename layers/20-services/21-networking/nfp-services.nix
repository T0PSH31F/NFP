# layers/20-services/21-networking/nfp-services.nix
# Consumer engine binding nfp.services contracts to Caddy, Prometheus, Restic, and Firewall.
{ config, lib, ... }@args:
with lib;
let
  inputs = args.inputs or { };
  localHost = config.networking.hostName;
  tailnetDomain = config.layers.meta.tailnetDomain;
  fleetAddresses = config.layers.meta.fleetAddresses or { };
  enabledServices = filterAttrs (_name: svc: svc.enable) (config.nfp.services or { });

  # Caddy reverse-proxy virtual hosts — tailnet contracts use tailnetDomain, never generic domain.
  # Public WAN routes remain on publicDomain via explicit Caddy virtualHosts in machine configs.
  # Only generate local Caddy routes for services running on this host.
  # Remote services (different host) are proxied by their own host's Caddy.
  localServices = filterAttrs (_: s: s.host == localHost) enabledServices;

  # Also gather enabled service contracts from peer fleet machines so hosts with
  # --accept-dns=false (like luffy) resolve every <service>.nfp.nix via /etc/hosts.
  remoteFleetConfigs =
    if (inputs ? self && inputs.self ? nixosConfigurations) then
      filterAttrs (name: _cfg: name != localHost) inputs.self.nixosConfigurations
    else
      { };
  remoteServicesList = flatten (
    map (
      remoteName:
      attrValues (
        filterAttrs (_: s: s.enable) (remoteFleetConfigs.${remoteName}.config.nfp.services or { })
      )
    ) (attrNames remoteFleetConfigs)
  );
  allContractServices = (attrValues localServices) ++ remoteServicesList;
  servicesWithHostIp = filter (s: fleetAddresses ? ${s.host}) allContractServices;
  contractHostsByIp = mapAttrs (
    _ip: svcs: unique (map (s: "${s.tailnetName}.${tailnetDomain}") svcs)
  ) (groupBy (s: fleetAddresses.${s.host}) servicesWithHostIp);
  authentikEnabled = config.layers.layer-20.services.auth.authentik.enable or false;
  authentikPort = config.layers.layer-20.services.auth.authentik.port or 9000;
  contractVirtualHosts = mapAttrs' (
    _name: svc:
    let
      hostDomain = "${svc.tailnetName}.${config.layers.meta.tailnetDomain}";
      tlsDirective = if svc.tls == "headscale" || svc.tls == "internal-ca" then "tls internal" else "";
      siteAddress = if svc.tls == "none" then "http://${hostDomain}" else hostDomain;
      proxyBlock =
        if svc.sso.enable && authentikEnabled then
          ''
            handle /outpost.goauthentik.io/* {
              reverse_proxy localhost:${toString authentikPort}
            }
            handle /health {
              reverse_proxy ${svc.bind}:${toString svc.port}
            }
            handle /api/health {
              reverse_proxy ${svc.bind}:${toString svc.port}
            }
            handle {
              forward_auth localhost:${toString authentikPort} {
                uri /outpost.goauthentik.io/auth/caddy
                copy_headers X-Authentik-Username X-Authentik-Groups X-Authentik-Entitlements X-Authentik-Email X-Authentik-Name X-Authentik-Uid
                trusted_proxies private_ranges
              }
              reverse_proxy ${svc.bind}:${toString svc.port}
            }
          ''
        else
          "reverse_proxy ${svc.bind}:${toString svc.port}";
      extraConfigLines = filter (x: x != "") [
        tlsDirective
        proxyBlock
      ];
    in
    nameValuePair siteAddress {
      extraConfig = concatStringsSep "\n" extraConfigLines;
    }
  ) localServices;

  # Prometheus scrape configs
  metricsServices = filterAttrs (_: s: s.metrics.enable && s.metrics.port > 0) enabledServices;
  contractScrapeConfigs = mapAttrsToList (name: svc: {
    job_name = "contract-${name}";
    static_configs = [
      {
        targets = [ "${svc.bind}:${toString svc.metrics.port}" ];
        labels = {
          service = name;
          machine = svc.host;
        };
      }
    ];
  }) metricsServices;

  # Aggregated backup paths
  contractBackupPaths = concatLists (mapAttrsToList (_: s: s.backup.paths) enabledServices);
in
{
  imports = [
    ../../80-lib/81-helpers/mkServiceContract.nix
  ];

  config = mkMerge [
    (mkIf (contractHostsByIp != { }) {
      networking.hosts = contractHostsByIp;
    })

    (mkIf ((config.services.caddy.enable or false) && contractVirtualHosts != { }) {
      services.caddy.virtualHosts = contractVirtualHosts;
    })

    (mkIf
      (
        ((config.services.prometheus.enable or false) || (config.services.victoriametrics.enable or false))
        && contractScrapeConfigs != [ ]
      )
      {
        services.prometheus.scrapeConfigs = mkIf (config.services.prometheus.enable or false
        ) contractScrapeConfigs;
        services.victoriametrics.prometheusConfig.scrape_configs =
          mkIf (config.services.victoriametrics.enable or false)
            contractScrapeConfigs;
      }
    )

    (mkIf
      ((config.layers.layer-20.services.backups.restic.enable or false) && contractBackupPaths != [ ])
      {
        layers.layer-20.services.backups.restic.paths = contractBackupPaths;
      }
    )
  ];
}
