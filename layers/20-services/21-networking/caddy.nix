{
  config,
  lib,
  pkgs,
  ...
}:
with lib;
{
  options.services.caddy-server = {
    enable = mkEnableOption "Caddy web server";

    email = mkOption {
      type = types.str;
      default = "";
      description = "Email for Let's Encrypt certificates";
    };

    virtualHosts = mkOption {
      type = types.attrsOf (
        types.submodule {
          options = {
            extraConfig = mkOption {
              type = types.lines;
              default = "";
              description = "Extra Caddy configuration";
            };
            useACMEHost = mkOption {
              type = types.nullOr types.str;
              default = null;
              description = "Use ACME certificate for this host";
            };
            serverAliases = mkOption {
              type = types.listOf types.str;
              default = [ ];
              description = "Alternative names for this host";
            };
          };
        }
      );
      default = { };
      description = "Virtual hosts configuration";
    };
  };

  options.layers.layer-20.services.config.reverseProxy = {
    routes = mkOption {
      type = types.attrsOf types.int;
      default = { };
      description = "Registry of subdomains to localhost ports. E.g. { ollama = 11434; }";
    };
  };

  config = mkMerge [
    {
      nfp.services.caddy = {
        enable = config.services.caddy-server.enable;
        host = config.networking.hostName;
        bind = "127.0.0.1";
        port = 2019;
        tailnetName = "caddy";
        tls = "headscale";
        healthcheck = {
          enable = true;
          path = "/config/";
          expectedStatus = [ 200 ];
        };
        homepage = {
          enable = true;
          category = "zoro";
          order = 20;
          title = "Caddy";
          subtitle = "Santoryu Navigation Routes";
          icon = "caddy";
          metric = {
            mode = "native-api";
            adapter = "caddy";
            fields = [
              "routes"
              "uptime"
            ];
          };
        };
      };
    }
    (mkIf config.services.caddy-server.enable {
      security.acme.acceptTerms = true;
      # Bypass local AdGuardHome wildcard rewrites (127.0.0.1:53) during DNS-01 propagation checks
      security.acme.defaults.dnsResolver = mkDefault "1.1.1.1:53";

      services.caddy = {
        enable = true;

        globalConfig = mkIf (config.services.caddy-server.email != "") ''
          email ${config.services.caddy-server.email}
        '';

        virtualHosts =
          let
            baseVirtualHosts = mapAttrs (
              _name: value:
              filterAttrs (_: v: v != null) {
                inherit (value) extraConfig useACMEHost serverAliases;
              }
            ) config.services.caddy-server.virtualHosts;

            # Registry routes are public Caddy routes via *.publicDomain (lovelain.duckdns.org).
            # Tailnet-only routes must NOT use this registry — they use nfp.services + tailnetDomain.
            registryRoutes = mapAttrs' (
              subdomain: port:
              nameValuePair "http://${subdomain}.${config.layers.meta.publicDomain}" {
                extraConfig = ''
                  reverse_proxy localhost:${toString port}
                '';
              }
            ) config.layers.layer-20.services.config.reverseProxy.routes;
          in
          if config.layers.layer-20.services.config.reverseProxy.routes != { } then
            lib.mkMerge [
              baseVirtualHosts
              registryRoutes
            ]
          else
            baseVirtualHosts;
      };

      # Firewall
      networking.firewall.allowedTCPPorts = [
        80
        443
      ];
      networking.firewall.allowedUDPPorts = [ 443 ]; # For QUIC

      # Trust Caddy's internal PKI root CA in local NSS/browser stores so *.tailnet HTTPS sites validate cleanly
      systemd.services.caddy-trust-local-ca = {
        description = "Export and trust Caddy local root CA for browser NSS databases";
        wantedBy = [ "multi-user.target" ];
        after = [ "caddy.service" ];
        wants = [ "caddy.service" ];
        serviceConfig = {
          Type = "oneshot";
          RemainAfterExit = true;
        };
        script =
          let
            primaryUser = config.layers.meta.primaryUser or "t0psh31f";
            caSrc = "/var/lib/caddy/.local/share/caddy/pki/authorities/local/root.crt";
            caDst = "/etc/ssl/caddy-local-ca.crt";
          in
          ''
            for _ in $(seq 1 20); do
              [ -s "${caSrc}" ] && break
              sleep 1
            done
            if [ ! -s "${caSrc}" ]; then
              echo "Caddy local root CA not found at ${caSrc}; skipping trust sync"
              exit 0
            fi
            install -m 0644 "${caSrc}" "${caDst}"

            trust_nss_db() {
              local dbdir="$1"
              [ -d "$dbdir" ] || return 0
              ${pkgs.nssTools}/bin/certutil -d "sql:$dbdir" -D -n "NFP Caddy Local Authority" >/dev/null 2>&1 || true
              ${pkgs.nssTools}/bin/certutil -d "sql:$dbdir" -A -n "NFP Caddy Local Authority" -t "C,," -i "${caDst}" || true
            }

            user_home="/home/${primaryUser}"
            if [ -d "$user_home" ]; then
              trust_nss_db "$user_home/.pki/nssdb"
              for prof in "$user_home"/.librewolf/*.default* "$user_home"/.mozilla/firefox/*.default*; do
                trust_nss_db "$prof"
              done
              if [ -d "$user_home/.pki/nssdb" ]; then
                chown -R "${primaryUser}" "$user_home/.pki/nssdb" || true
              fi
            fi
          '';
      };

      # Ensure data is persisted
      environment.persistence."/persist" = mkIf config.layers.layer-10.system.config.impermanence.enable {
        directories = [
          "/var/lib/caddy"
        ];
      };
    })
  ];
}
