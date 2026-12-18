# layers/20-services/23-media/nixarr.nix
# Declarative nixarr media server stack module for NFP.

{
  config,
  lib,
  pkgs,
  inputs,
  ...
}:
with lib;
let
  cfg = config.layers.layer-20.services.config.nixarr-stack;
in
{
  options.layers.layer-20.services.config.nixarr-stack = {
    enable = mkEnableOption "nixarr unified media server stack";

    mediaDir = mkOption {
      type = types.str;
      default = "/data/media";
      description = "Root media library directory owned by root.";
    };

    stateDir = mkOption {
      type = types.str;
      default = "/data/.state/nixarr";
      description = "State directory for nixarr service persistence.";
    };

    mediaUsers = mkOption {
      type = types.listOf types.str;
      default = [ "t0psh31f" ];
      description = "Human user accounts granted access to media directories.";
    };
  };

  config = mkIf cfg.enable {
    # nixarr-py rebuild: nixarr/lib/nixarr-py/python-deps.nix keys a Jellyfin
    # OpenAPI-spec hash table that stops at 10.11.11 while nixpkgs ships 12.2.
    nixarr.nixarr-py.package = lib.mkForce (
      pkgs.python3Packages.buildPythonPackage {
        pname = "nixarr-py";
        version = "0.1.0";
        pyproject = true;
        src = inputs.nixarr.outPath + "/nixarr/lib/nixarr-py";
        build-system = [ pkgs.python3Packages.setuptools ];
        dependencies = pkgs.callPackage (inputs.nixarr.outPath + "/nixarr/lib/nixarr-py/python-deps.nix") {
          jellyfin = pkgs.jellyfin.overrideAttrs (_old: {
            version = "10.11.11";
            __intentionallyOverridingVersion = true;
          });
        };
      }
    );

    # NixOS Nixarr module options
    nixarr = {
      enable = true;
      inherit (cfg) mediaDir stateDir mediaUsers;

      jellyfin.enable = true;
      komga.enable = true;
      audiobookshelf.enable = true;
      seerr.enable = true;
      lidarr.enable = true;
      bazarr.enable = true;
      recyclarr = {
        enable = true;
        configuration = {
          sonarr.web-1080p = {
            base_url = "http://localhost:8989";
            api_key = "!env_var SONARR_API_KEY";
            quality_definition.type = "series";
            quality_profiles = [
              {
                trash_id = "72dae194fc92bf828f32cde7744e51a1"; # WEB-1080p
                reset_unmatched_scores.enabled = true;
              }
            ];
            custom_format_groups.add = [
              { trash_id = "158188097a58d7687dee647e04af0da3"; } # Golden Rule HD
              { trash_id = "85fae4a2294965b75710ef2989c850eb"; } # Streaming Services HD/UHD boost
              { trash_id = "59c3af66780d08332fdc64e68297098f"; } # Unwanted Formats
            ];
          };
          radarr.hd-bluray-web = {
            base_url = "http://localhost:7878";
            api_key = "!env_var RADARR_API_KEY";
            quality_definition.type = "movie";
            quality_profiles = [
              {
                trash_id = "d1d67249d3890e49bc12e275d989a7e9"; # HD Bluray + WEB
                reset_unmatched_scores.enabled = true;
              }
            ];
            custom_format_groups.add = [
              { trash_id = "f8bf8eab4617f12dfdbd16303d8da245"; } # Golden Rule HD
              { trash_id = "a3ac6af01d78e4f21fcb75f601ac96df"; } # Unwanted Formats
            ];
          };
        };
      };
      qbittorrent.enable = true;
      sabnzbd.enable = true;
      autobrr.enable = true;
      anchorr.enable = true;
      shelfmark.enable = true;
      sonarr.enable = true;
      radarr.enable = true;
      prowlarr.enable = true;

      plex.enable = false; # Explicitly disabled (conflicts with Jellyfin)
    };

    # Override upstream nixarr setting deprecated services.sabnzbd.configFile
    services.sabnzbd.configFile = mkForce null;

    # Komga native Authentik OIDC integration
    services.komga.settings = mkIf (config.layers.layer-20.services.auth.authentik.enable or false) (
      let
        authDomain = config.layers.layer-20.services.auth.authentik.domain;
        authLocal = "http://127.0.0.1:${
          toString (config.layers.layer-20.services.auth.authentik.port or 9000)
        }";
      in
      {
        komga.oauth2-account-creation = true;
        komga.oidc-email-verification = false;
        spring.security.oauth2.client = {
          registration.authentik = {
            client-id = "komga";
            client-name = "LoveLain SSO";
            scope = [
              "openid"
              "profile"
              "email"
            ];
            authorization-grant-type = "authorization_code";
            redirect-uri = "{baseUrl}/login/oauth2/code/{registrationId}";
          };
          # Use explicit local backend endpoints instead of issuer-uri so Komga
          # does not crash at JVM startup if Caddy serves a self-signed ACME
          # fallback cert or Authentik is still booting.
          provider.authentik = {
            authorization-uri = "https://${authDomain}/application/o/authorize/";
            token-uri = "${authLocal}/application/o/token/";
            user-info-uri = "${authLocal}/application/o/userinfo/";
            jwk-set-uri = "${authLocal}/application/o/komga/jwks/";
            user-name-attribute = "preferred_username";
          };
        };
      }
    );

    systemd.services.komga-oidc-env =
      mkIf (config.layers.layer-20.services.auth.authentik.enable or false)
        {
          description = "Provision Komga OIDC client secret from Authentik runtime env";
          wantedBy = [ "multi-user.target" ];
          before = [ "komga.service" ];
          after = [ "postgresql-authentik-setup.service" ];
          requires = [ "postgresql-authentik-setup.service" ];
          serviceConfig = {
            Type = "oneshot";
            RemainAfterExit = true;
          };
          script = ''
            install -d -m 0750 -o komga -g media /var/lib/komga
            if [ -r /var/lib/authentik/runtime.env ]; then
              . /var/lib/authentik/runtime.env
              if [ -n "''${OIDC_KOMGA_SECRET:-}" ]; then
                umask 077
                printf 'SPRING_SECURITY_OAUTH2_CLIENT_REGISTRATION_AUTHENTIK_CLIENT_SECRET=%s\n' "$OIDC_KOMGA_SECRET" > /var/lib/komga/oidc.env.tmp
                chown komga:media /var/lib/komga/oidc.env.tmp
                chmod 0600 /var/lib/komga/oidc.env.tmp
                mv /var/lib/komga/oidc.env.tmp /var/lib/komga/oidc.env
              fi
            fi
          '';
        };

    systemd.services.komga = mkIf (config.layers.layer-20.services.auth.authentik.enable or false) {
      after = [
        "komga-oidc-env.service"
        "authentik.service"
      ];
      requires = [ "komga-oidc-env.service" ];
      serviceConfig = {
        EnvironmentFile = [ "/var/lib/komga/oidc.env" ];
        RestartSec = "5s";
      };
    };

    systemd.services.jellyfin-sso-config =
      mkIf (config.layers.layer-20.services.auth.authentik.enable or false)
        (
          let
            authDomain = config.layers.layer-20.services.auth.authentik.domain;
          in
          {
            description = "Sync Jellyfin SSO-Auth OIDC client secret from Authentik runtime env";
            wantedBy = [ "multi-user.target" ];
            before = [ "jellyfin.service" ];
            after = [ "postgresql-authentik-setup.service" ];
            requires = [ "postgresql-authentik-setup.service" ];
            serviceConfig = {
              Type = "oneshot";
              RemainAfterExit = true;
            };
            script = ''
                            CFG_DIR="${cfg.stateDir}/jellyfin/data/plugins/configurations"
                            CFG_FILE="$CFG_DIR/SSO-Auth.xml"
                            if [ -r /var/lib/authentik/runtime.env ]; then
                              . /var/lib/authentik/runtime.env
                              if [ -n "''${OIDC_JELLYFIN_SECRET:-}" ]; then
                                install -d -m 0750 -o jellyfin -g media "$CFG_DIR"
                                umask 077
                                ${pkgs.python3}/bin/python3 - "$CFG_FILE.tmp" "https://${authDomain}/application/o/jellyfin/" "$OIDC_JELLYFIN_SECRET" <<'PY'
              import sys, xml.sax.saxutils as x
              out, endpoint, secret = sys.argv[1], x.escape(sys.argv[2]), x.escape(sys.argv[3])
              open(out, "w").write(f"""<?xml version="1.0" encoding="utf-8"?>
              <PluginConfiguration xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:xsd="http://www.w3.org/2001/XMLSchema">
                <SamlConfigs />
                <OidConfigs>
                  <item>
                    <key><string>authentik</string></key>
                    <value>
                      <PluginConfiguration>
                        <OidEndpoint>{endpoint}</OidEndpoint>
                        <OidClientId>jellyfin</OidClientId>
                        <OidSecret>{secret}</OidSecret>
                        <Enabled>true</Enabled>
                        <EnableAuthorization>true</EnableAuthorization>
                        <EnableAllFolders>true</EnableAllFolders>
                        <EnabledFolders />
                        <AdminRoles><string>NFP Admins</string></AdminRoles>
                        <Roles>
                          <string>NFP Admins</string>
                          <string>Family</string>
                          <string>Friends</string>
                          <string>VIP</string>
                        </Roles>
                        <EnableFolderRoles>false</EnableFolderRoles>
                        <EnableLiveTvRoles>false</EnableLiveTvRoles>
                        <EnableLiveTv>false</EnableLiveTv>
                        <EnableLiveTvManagement>false</EnableLiveTvManagement>
                        <FolderRoleMappings />
                        <RoleClaim>groups</RoleClaim>
                        <OidScopes>
                          <string>profile</string>
                          <string>email</string>
                        </OidScopes>
                        <SchemeOverride>https</SchemeOverride>
                        <PortOverride xsi:nil="true" />
                        <NewPath>true</NewPath>
                        <CanonicalLinks />
                        <DefaultUsernameClaim>preferred_username</DefaultUsernameClaim>
                        <DisableHttps>false</DisableHttps>
                        <DisablePushedAuthorization>false</DisablePushedAuthorization>
                        <DoNotValidateEndpoints>false</DoNotValidateEndpoints>
                        <DoNotValidateIssuerName>false</DoNotValidateIssuerName>
                        <DoNotLoadProfile>false</DoNotLoadProfile>
                      </PluginConfiguration>
                    </value>
                  </item>
                </OidConfigs>
              </PluginConfiguration>
              """)
              PY
                                chown jellyfin:media "$CFG_FILE.tmp"
                                chmod 0600 "$CFG_FILE.tmp"
                                mv "$CFG_FILE.tmp" "$CFG_FILE"
                              fi
                            fi

                            BRAND_DIR="${cfg.stateDir}/jellyfin/config"
                            BRAND_FILE="$BRAND_DIR/branding.xml"
                            install -d -m 0750 -o jellyfin -g media "$BRAND_DIR"
                            cp -f ${pkgs.writeText "jellyfin-branding.xml" ''
                              <?xml version="1.0" encoding="utf-8"?>
                              <BrandingOptions xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:xsd="http://www.w3.org/2001/XMLSchema">
                                <LoginDisclaimer>Enter the Wired Cinema&lt;br/&gt;&lt;br/&gt;&lt;form action="/sso/OID/start/authentik"&gt;&lt;button class="raised block emby-button button-submit"&gt;Sign in with LoveLain SSO&lt;/button&gt;&lt;/form&gt;</LoginDisclaimer>
                                <CustomCss>
                                  :root { --accent: #d2738a; --accent-soft: #e793a8; --cream: #dfd5bc; }
                                  html, body, .backgroundContainer, .mainAnimatedPages, .page { background-color: #030205 !important; color: #dfd5bc !important; }
                                  .skinHeader, .mainDrawer { background-color: rgba(6, 4, 9, 0.94) !important; border-bottom: 1px solid rgba(210, 115, 138, 0.4) !important; }
                                  .button-submit, .emby-button.button-submit { background: transparent !important; border: 2px solid #dfd5bc !important; color: #dfd5bc !important; border-radius: 999px !important; }
                                  .button-submit:hover { background: #d2738a !important; border-color: #d2738a !important; color: #000000 !important; }
                                  .cardBox { background-color: #09060d !important; border: 1px solid rgba(210, 115, 138, 0.25) !important; }
                                  .itemProgressBarForeground, .mdl-slider__background-lower { background-color: #d2738a !important; }
                                  .headerTabs .emby-tab-button-active, a { color: #d2738a !important; }
                                </CustomCss>
                                <SplashscreenEnabled>true</SplashscreenEnabled>
                                <SplashscreenLocation>/data/.state/nixarr/jellyfin/data/data/splashscreen-upload.gif</SplashscreenLocation>
                              </BrandingOptions>
                            ''} "$BRAND_FILE.tmp"
                            chown jellyfin:media "$BRAND_FILE.tmp"
                            chmod 0600 "$BRAND_FILE.tmp"
                            mv "$BRAND_FILE.tmp" "$BRAND_FILE"
            '';
          }
        );

    users.users.jellyfin.extraGroups = [
      "video"
      "render"
    ];

    systemd.services.jellyfin-plugins-config = {
      description = "Register Jellyfin Netflix-experience plugin repositories (Jellyfin Enhanced, Intro Skipper, Gelato)";
      wantedBy = [ "multi-user.target" ];
      before = [ "jellyfin.service" ];
      serviceConfig = {
        Type = "oneshot";
        RemainAfterExit = true;
      };
      script = ''
                SYS_XML="${cfg.stateDir}/jellyfin/config/system.xml"
                if [ -f "$SYS_XML" ]; then
                  ${pkgs.python3}/bin/python3 - "$SYS_XML" <<'PY'
        import os
        import sys
        import xml.etree.ElementTree as ET

        sys_xml = sys.argv[1]
        repos = [
            ("Jellyfin Stable", "https://repo.jellyfin.org/files/plugin/manifest.json"),
            ("Jellyfin Enhanced", "https://raw.githubusercontent.com/n00bcodr/jellyfin-plugins/main/manifest.json"),
            ("Intro Skipper", "https://intro-skipper.org/manifest.json"),
            ("Gelato", "https://raw.githubusercontent.com/lostb1t/Gelato/refs/heads/gh-pages/repository.json"),
        ]

        try:
            tree = ET.parse(sys_xml)
        except ET.ParseError as exc:
            print(f"Skipping plugin repository seed; failed to parse {sys_xml}: {exc}", file=sys.stderr)
            sys.exit(0)

        root = tree.getroot()
        repos_el = root.find("PluginRepositories")
        if repos_el is None:
            repos_el = ET.SubElement(root, "PluginRepositories")

        existing_urls = {
            (el.findtext("Url") or "").strip()
            for el in repos_el.findall("RepositoryInfo")
        }

        changed = False
        for name, url in repos:
            if url not in existing_urls:
                info = ET.SubElement(repos_el, "RepositoryInfo")
                ET.SubElement(info, "Name").text = name
                ET.SubElement(info, "Url").text = url
                ET.SubElement(info, "Enabled").text = "true"
                changed = True

        if changed:
            ET.indent(tree, space="  ")
            tmp_path = sys_xml + ".tmp"
            tree.write(tmp_path, encoding="utf-8", xml_declaration=True)
            os.chmod(tmp_path, 0o644)
            os.replace(tmp_path, sys_xml)
        PY
                  chown jellyfin:media "$SYS_XML" || true
                fi
      '';
    };

    systemd.services.jellyfin = mkMerge [
      {
        after = [ "jellyfin-plugins-config.service" ];
        wants = [ "jellyfin-plugins-config.service" ];
      }
      (mkIf (config.layers.layer-20.services.auth.authentik.enable or false) {
        after = [ "jellyfin-sso-config.service" ];
        requires = [ "jellyfin-sso-config.service" ];
      })
      (mkIf (config.hardware.nvidia.enable or false) {
        serviceConfig.PrivateDevices = mkForce false;
        environment.LD_LIBRARY_PATH = mkDefault "/run/opengl-driver/lib";
      })
    ];

    services.audiobookshelf = {
      host = lib.mkForce "0.0.0.0";
      openFirewall = true;
    };

    services.readarr = {
      enable = true;
      dataDir = "${cfg.stateDir}/readarr";
      openFirewall = false;
    };

    users.users.readarr.extraGroups = [ "media" ];

    users.users.seanime = {
      isSystemUser = true;
      group = "media";
    };

    systemd.services.seanime = {
      description = "Seanime Anime & Manga Media Server";
      wantedBy = [ "multi-user.target" ];
      after = [ "network.target" ];
      serviceConfig = {
        User = "seanime";
        Group = "media";
        ExecStartPre = "+${pkgs.coreutils}/bin/install -d -m 0750 -o seanime -g media ${cfg.stateDir}/seanime";
        ExecStart = "${lib.getExe pkgs.seanime} --host 127.0.0.1 --port 43211 --datadir ${cfg.stateDir}/seanime";
        Restart = "on-failure";
        RestartSec = 5;
      };
    };

    # Declarative nfp.services contracts for nixarr media services
    nfp.services = {
      jellyfin = {
        enable = true;
        host = config.networking.hostName;
        bind = "127.0.0.1";
        port = 8096;
        tailnetName = "jellyfin";
        tls = "headscale";
        backup.paths = [ "${cfg.stateDir}/jellyfin" ];
        healthcheck = {
          enable = true;
          path = "/";
          expectedStatus = [
            200
            302
          ];
        };
        homepage = {
          enable = true;
          category = "vegapunk";
          order = 10;
          title = "Jellyfin";
          subtitle = "Stella — Genius Center";
          icon = "jellyfin";
          satellite = "stella";
          metric = {
            mode = "native-api";
            adapter = "jellyfin";
            fields = [
              "activeStreams"
              "movies"
              "series"
              "musicAlbums"
            ];
          };
        };
      };

      komga = {
        enable = true;
        host = config.networking.hostName;
        bind = "127.0.0.1";
        port = 25600;
        tailnetName = "komga";
        tls = "headscale";
        backup.paths = [ "${cfg.stateDir}/komga" ];
        homepage = {
          enable = true;
          category = "robin";
          order = 10;
          title = "Komga";
          subtitle = "Manga Scrolls Archive";
          icon = "komga";
          metric = {
            mode = "native-api";
            adapter = "komga";
            fields = [
              "books"
              "series"
            ];
          };
        };
      };

      audiobookshelf = {
        enable = true;
        host = config.networking.hostName;
        bind = "0.0.0.0";
        port = 9292;
        tailnetName = "audiobookshelf";
        tls = "headscale";
        backup.paths = [ "${cfg.stateDir}/audiobookshelf" ];
        homepage = {
          enable = true;
          category = "robin";
          order = 20;
          title = "Audiobookshelf";
          subtitle = "Ancient Audio Archives";
          icon = "audiobookshelf";
          metric = {
            mode = "native-api";
            adapter = "audiobookshelf";
            fields = [
              "items"
              "authors"
            ];
          };
        };
        healthcheck = {
          enable = true;
          path = "/";
          expectedStatus = [
            200
            302
          ];
        };
      };

      sonarr = {
        enable = true;
        host = config.networking.hostName;
        bind = "127.0.0.1";
        port = 8989;
        tailnetName = "sonarr";
        tls = "headscale";
        backup.paths = [ "${cfg.stateDir}/sonarr" ];
        homepage = {
          enable = true;
          category = "vegapunk";
          order = 20;
          title = "Sonarr";
          subtitle = "Shaka — Good";
          icon = "sonarr";
          satellite = "shaka";
          metric = {
            mode = "native-api";
            adapter = "sonarr";
            fields = [
              "series"
              "episodes"
            ];
          };
        };
        healthcheck = {
          enable = true;
          path = "/";
          expectedStatus = [
            200
            401
          ];
        };
      };

      radarr = {
        enable = true;
        host = config.networking.hostName;
        bind = "127.0.0.1";
        port = 7878;
        tailnetName = "radarr";
        tls = "headscale";
        backup.paths = [ "${cfg.stateDir}/radarr" ];
        homepage = {
          enable = true;
          category = "vegapunk";
          order = 30;
          title = "Radarr";
          subtitle = "Lilith — Evil";
          icon = "radarr";
          satellite = "lilith";
          metric = {
            mode = "native-api";
            adapter = "radarr";
            fields = [ "movies" ];
          };
        };
      };

      prowlarr = {
        enable = true;
        host = config.networking.hostName;
        bind = "127.0.0.1";
        port = 9696;
        tailnetName = "prowlarr";
        tls = "headscale";
        backup.paths = [ "${cfg.stateDir}/prowlarr" ];
        homepage = {
          enable = true;
          category = "vegapunk";
          order = 40;
          title = "Prowlarr";
          subtitle = "Edison — Thinking";
          icon = "prowlarr";
          satellite = "edison";
          metric = {
            mode = "native-api";
            adapter = "prowlarr";
            fields = [ "indexers" ];
          };
        };
      };

      seerr = {
        enable = true;
        host = config.networking.hostName;
        bind = "127.0.0.1";
        port = 5055;
        tailnetName = "seerr";
        tls = "headscale";
        backup.paths = [ "${cfg.stateDir}/seerr" ];
        healthcheck = {
          enable = true;
          path = "/";
          expectedStatus = [
            200
            307
          ];
        };
        homepage = {
          enable = true;
          category = "vegapunk";
          order = 50;
          title = "Overseerr";
          subtitle = "York — Greed";
          icon = "overseerr";
          satellite = "york";
          metric = {
            mode = "native-api";
            adapter = "seerr";
            fields = [ "requests" ];
          };
        };
      };

      qbittorrent = {
        enable = true;
        host = config.networking.hostName;
        bind = "127.0.0.1";
        port = 8085;
        tailnetName = "qbittorrent";
        tls = "headscale";
        backup.paths = [ "${cfg.stateDir}/qbittorrent" ];
        homepage = {
          enable = true;
          category = "vegapunk";
          order = 60;
          title = "qBittorrent";
          subtitle = "Torrent Seedbox";
          icon = "qbittorrent";
          satellite = null;
          metric = {
            mode = "native-api";
            adapter = "qbittorrent";
            fields = [
              "torrentCount"
              "dlSpeed"
              "ulSpeed"
            ];
          };
        };
      };

      lidarr = {
        enable = true;
        host = config.networking.hostName;
        bind = "127.0.0.1";
        port = 8686;
        tailnetName = "lidarr";
        tls = "headscale";
        backup.paths = [ "${cfg.stateDir}/lidarr" ];
        homepage = {
          enable = true;
          category = "brook";
          order = 35;
          title = "Lidarr";
          subtitle = "Soul King Discography 💀🎵";
          icon = "lidarr";
          satellite = null;
          metric = {
            mode = "native-api";
            adapter = "lidarr";
            fields = [
              "artists"
              "albums"
            ];
          };
        };
        healthcheck = {
          enable = true;
          path = "/";
          expectedStatus = [
            200
            401
          ];
        };
      };

      bazarr = {
        enable = true;
        host = config.networking.hostName;
        bind = "127.0.0.1";
        port = 6767;
        tailnetName = "bazarr";
        tls = "headscale";
        backup.paths = [ "${cfg.stateDir}/bazarr" ];
        homepage = {
          enable = true;
          category = "vegapunk";
          order = 45;
          title = "Bazarr";
          subtitle = "Pythagoras — Wisdom";
          icon = "bazarr";
          satellite = "pythagoras";
          metric = {
            mode = "native-api";
            adapter = "bazarr";
            fields = [
              "subtitles"
            ];
          };
        };
        healthcheck = {
          enable = true;
          path = "/";
          expectedStatus = [
            200
            401
          ];
        };
      };

      readarr = {
        enable = true;
        host = config.networking.hostName;
        bind = "127.0.0.1";
        port = 8787;
        tailnetName = "readarr";
        tls = "headscale";
        backup.paths = [ "${cfg.stateDir}/readarr" ];
        homepage = {
          enable = true;
          category = "robin";
          order = 25;
          title = "Readarr";
          subtitle = "Poneglyph Book Finder";
          icon = "readarr";
          satellite = null;
        };
        healthcheck = {
          enable = true;
          path = "/";
          expectedStatus = [
            200
            401
          ];
        };
      };

      shelfmark = {
        enable = true;
        host = config.networking.hostName;
        bind = "127.0.0.1";
        port = 8084;
        tailnetName = "shelfmark";
        tls = "headscale";
        backup.paths = [ "${cfg.stateDir}/shelfmark" ];
        homepage = {
          enable = true;
          category = "robin";
          order = 26;
          title = "Shelfmark";
          subtitle = "Book & Audiobook Requests";
          dashboardUrl = "https://shelfmark.lovelain.lol";
          icon = "readarr";
          satellite = null;
        };
        healthcheck = {
          enable = true;
          path = "/";
          expectedStatus = [
            200
            302
            401
          ];
        };
      };

      seanime = {
        enable = true;
        host = config.networking.hostName;
        bind = "127.0.0.1";
        port = 43211;
        tailnetName = "seanime";
        tls = "headscale";
        backup.paths = [ "${cfg.stateDir}/seanime" ];
        homepage = {
          enable = true;
          category = "luffy";
          order = 12;
          title = "Seanime";
          subtitle = "Anime & Manga Server";
          dashboardUrl = "https://seanime.lovelain.lol";
          icon = "jellyfin";
          satellite = null;
        };
        healthcheck = {
          enable = true;
          path = "/";
          expectedStatus = [
            200
            302
            401
          ];
        };
      };
    };

    # Impermanence state persistence for nixarr state directory
    environment.persistence."/persist" =
      mkIf (config.layers.layer-10.system.config.impermanence.enable or false)
        {
          directories = [
            cfg.stateDir
          ];
        };
  };
}
