{
  config,
  lib,
  pkgs,
  ...
}:
with lib;
{
  options.services.mautrix-bridges = {
    enable = mkEnableOption "Mautrix bridges for Matrix";

    homeserverUrl = mkOption {
      type = types.str;
      default = "http://localhost:8008";
      description = "URL of the Matrix homeserver";
    };

    homeserverDomain = mkOption {
      type = types.str;
      default =
        if (config.services.matrix-synapse.enable or false) then
          (config.services.matrix-synapse.settings.server_name or "matrix.lovelain.lol")
        else
          "matrix.lovelain.lol";
      description = "Domain of the Matrix homeserver";
    };

    # Individual bridge toggles
    telegram = {
      enable = mkEnableOption "Mautrix-Telegram bridge";
      port = mkOption {
        type = types.int;
        default = 29317;
        description = "Port for Telegram bridge";
      };
    };

    whatsapp = {
      enable = mkEnableOption "Mautrix-WhatsApp bridge";
      port = mkOption {
        type = types.int;
        default = 29318;
        description = "Port for WhatsApp bridge";
      };
    };

    signal = {
      enable = mkEnableOption "Mautrix-Signal bridge";
      port = mkOption {
        type = types.int;
        default = 29328;
        description = "Port for Signal bridge";
      };
    };

    discord = {
      enable = mkEnableOption "Mautrix-Discord bridge";
      port = mkOption {
        type = types.int;
        default = 29334;
        description = "Port for Discord bridge";
      };
    };

    instagram = {
      enable = mkEnableOption "Mautrix-Instagram bridge (via mautrix-meta)";
      port = mkOption {
        type = types.int;
        default = 29330;
        description = "Port for Instagram bridge";
      };
    };

    facebook = {
      enable = mkEnableOption "Mautrix-Facebook bridge (via mautrix-meta)";
      port = mkOption {
        type = types.int;
        default = 29319;
        description = "Port for Facebook bridge";
      };
    };

    slack = {
      enable = mkEnableOption "Mautrix-Slack bridge";
      port = mkOption {
        type = types.int;
        default = 29335;
        description = "Port for Slack bridge";
      };
    };

    googlechat = {
      enable = mkEnableOption "Mautrix-Google Chat bridge";
      port = mkOption {
        type = types.int;
        default = 29320;
        description = "Port for Google Chat bridge";
      };
    };

    twitter = {
      enable = mkEnableOption "Mautrix-Twitter bridge";
      port = mkOption {
        type = types.int;
        default = 29327;
        description = "Port for Twitter bridge";
      };
    };

    gmessages = {
      enable = mkEnableOption "Mautrix-Google Messages bridge";
      port = mkOption {
        type = types.int;
        default = 29336;
        description = "Port for Google Messages bridge";
      };
    };

    gvoice = {
      enable = mkEnableOption "Mautrix-Google Voice bridge";
      port = mkOption {
        type = types.int;
        default = 29337;
        description = "Port for Google Voice bridge";
      };
    };

    linkedin = {
      enable = mkEnableOption "Mautrix-LinkedIn bridge";
      port = mkOption {
        type = types.int;
        default = 29338;
        description = "Port for LinkedIn bridge";
      };
    };
  };

  config = mkIf config.services.mautrix-bridges.enable {
    # Ensure bridges are started with Synapse without creating cyclic dependencies
    systemd.services.matrix-synapse = mkIf (config.services.matrix-synapse.enable or false) {
      wants =
        (optional config.services.mautrix-bridges.whatsapp.enable "mautrix-whatsapp.service")
        ++ (optional config.services.mautrix-bridges.signal.enable "mautrix-signal.service")
        ++ (optional config.services.mautrix-bridges.telegram.enable "mautrix-telegram.service")
        ++ (optional config.services.mautrix-bridges.discord.enable "mautrix-discord.service");
    };

    # ============================================================================
    # SECRETS (SOPS-NIX)
    # ============================================================================

    sops = mkIf config.services.mautrix-bridges.telegram.enable {
      secrets = {
        telegram_api_id = {
          sopsFile = ../../00-cyberia/03-treasure/secrets/external_services.yaml;
          mode = "0400";
        };
        telegram_api_hash = {
          sopsFile = ../../00-cyberia/03-treasure/secrets/external_services.yaml;
          mode = "0400";
        };
      };
      templates."mautrix-telegram.env" = {
        owner = "root";
        group = "root";
        mode = "0400";
        content = ''
          MAUTRIX_TELEGRAM_TELEGRAM_API_ID=json::${config.sops.placeholder.telegram_api_id}
          MAUTRIX_TELEGRAM_TELEGRAM_API_HASH=${config.sops.placeholder.telegram_api_hash}
        '';
      };
    };

    # Declarative E2EE pickle keys for bridgev2 Go bridges (mautrix-whatsapp, mautrix-signal)
    clan.core.vars.generators.mautrix-pickle-keys = mkIf (
      config.services.mautrix-bridges.whatsapp.enable || config.services.mautrix-bridges.signal.enable
    ) {
      files."whatsapp-env" = {
        secret = true;
        owner = "root";
        group = "root";
        mode = "0400";
      };
      files."signal-env" = {
        secret = true;
        owner = "root";
        group = "root";
        mode = "0400";
      };
      runtimeInputs = [ pkgs.openssl ];
      script = ''
        printf 'MAUTRIX_WHATSAPP_PICKLE_KEY=%s\n' "$(openssl rand -base64 32 | tr -d '\n')" > "$out/whatsapp-env"
        printf 'MAUTRIX_SIGNAL_PICKLE_KEY=%s\n' "$(openssl rand -base64 32 | tr -d '\n')" > "$out/signal-env"
      '';
    };

    # ============================================================================
    # NATIVE NIXOS SERVICES
    # ============================================================================

    services = {
      # Mautrix-Telegram (Native)
      mautrix-telegram = mkIf config.services.mautrix-bridges.telegram.enable {
        enable = true;
        serviceDependencies = [ "postgresql.service" ];
        environmentFile = config.sops.templates."mautrix-telegram.env".path;
        settings = {
          homeserver = {
            address = config.services.mautrix-bridges.homeserverUrl;
            domain = config.services.mautrix-bridges.homeserverDomain;
          };
          appservice = {
            address = "http://localhost:${toString config.services.mautrix-bridges.telegram.port}";
            port = config.services.mautrix-bridges.telegram.port;
            database = "postgresql:///mautrix-telegram?host=/run/postgresql";
          };
          bridge = {
            encryption = {
              allow = true;
              default = true;
              require = false;
            };
            permissions = {
              "*" = "relay";
              ${config.services.mautrix-bridges.homeserverDomain} = "user";
              "@t0psh31f:${config.services.mautrix-bridges.homeserverDomain}" = "admin";
            };
          };
        };
      };

      # Mautrix-WhatsApp (Native)
      mautrix-whatsapp = mkIf config.services.mautrix-bridges.whatsapp.enable {
        enable = true;
        serviceDependencies = [ "postgresql.service" ];
        environmentFile = config.clan.core.vars.generators.mautrix-pickle-keys.files."whatsapp-env".path;
        settings = {
          homeserver = {
            address = config.services.mautrix-bridges.homeserverUrl;
            domain = config.services.mautrix-bridges.homeserverDomain;
          };
          appservice = {
            address = "http://localhost:${toString config.services.mautrix-bridges.whatsapp.port}";
            port = config.services.mautrix-bridges.whatsapp.port;
          };
          database = {
            type = "postgres";
            uri = "postgresql:///mautrix-whatsapp?host=/run/postgresql";
          };
          encryption = {
            allow = true;
            default = true;
            require = false;
            pickle_key = "$MAUTRIX_WHATSAPP_PICKLE_KEY";
          };
          bridge = {
            permissions = {
              "*" = "relay";
              ${config.services.mautrix-bridges.homeserverDomain} = "user";
              "@t0psh31f:${config.services.mautrix-bridges.homeserverDomain}" = "admin";
            };
          };
        };
      };

      # Mautrix-Signal (Native)
      mautrix-signal = mkIf config.services.mautrix-bridges.signal.enable {
        enable = true;
        serviceDependencies = [ "postgresql.service" ];
        environmentFile = config.clan.core.vars.generators.mautrix-pickle-keys.files."signal-env".path;
        settings = {
          homeserver = {
            address = config.services.mautrix-bridges.homeserverUrl;
            domain = config.services.mautrix-bridges.homeserverDomain;
          };
          appservice = {
            address = "http://localhost:${toString config.services.mautrix-bridges.signal.port}";
            port = config.services.mautrix-bridges.signal.port;
          };
          database = {
            type = "postgres";
            uri = "postgresql:///mautrix-signal?host=/run/postgresql";
          };
          encryption = {
            allow = true;
            default = true;
            require = false;
            pickle_key = "$MAUTRIX_SIGNAL_PICKLE_KEY";
          };
          bridge = {
            permissions = {
              "*" = "relay";
              ${config.services.mautrix-bridges.homeserverDomain} = "user";
              "@t0psh31f:${config.services.mautrix-bridges.homeserverDomain}" = "admin";
            };
          };
        };
      };

      # Mautrix-Discord (Native)
      mautrix-discord = mkIf config.services.mautrix-bridges.discord.enable {
        enable = true;
        settings = {
          homeserver = {
            address = config.services.mautrix-bridges.homeserverUrl;
            domain = config.services.mautrix-bridges.homeserverDomain;
          };
          appservice = {
            address = "http://localhost:${toString config.services.mautrix-bridges.discord.port}";
            port = config.services.mautrix-bridges.discord.port;
            database = {
              type = "postgres";
              uri = "postgresql:///mautrix-discord?host=/run/postgresql";
            };
          };
          bridge = {
            encryption = {
              allow = true;
              default = true;
              require = false;
            };
            permissions = {
              "*" = "relay";
              ${config.services.mautrix-bridges.homeserverDomain} = "user";
              "@t0psh31f:${config.services.mautrix-bridges.homeserverDomain}" = "admin";
            };
          };
        };
      };
    };

    # Mautrix-Meta for Instagram (Native)
    services.mautrix-meta.instances.instagram = mkIf config.services.mautrix-bridges.instagram.enable {
      enable = true;
      settings = {
        homeserver = {
          address = config.services.mautrix-bridges.homeserverUrl;
          domain = config.services.mautrix-bridges.homeserverDomain;
        };
        appservice = {
          id = "instagram";
          bot = {
            username = "instagrambot";
            displayname = "Instagram bridge bot";
          };
          address = "http://localhost:${toString config.services.mautrix-bridges.instagram.port}";
          port = config.services.mautrix-bridges.instagram.port;
        };
        network = {
          mode = "instagram";
        };
        database = {
          type = "postgres";
          uri = "postgresql:///mautrix-instagram?host=/run/postgresql";
        };
        encryption = {
          allow = true;
          default = true;
          require = false;
        };
        bridge = {
          permissions = {
            "*" = "relay";
            ${config.services.mautrix-bridges.homeserverDomain} = "user";
            "@t0psh31f:${config.services.mautrix-bridges.homeserverDomain}" = "admin";
          };
        };
      };
    };

    # Mautrix-Meta for Facebook (Native)
    services.mautrix-meta.instances.facebook = mkIf config.services.mautrix-bridges.facebook.enable {
      enable = true;
      settings = {
        homeserver = {
          address = config.services.mautrix-bridges.homeserverUrl;
          domain = config.services.mautrix-bridges.homeserverDomain;
        };
        appservice = {
          id = "facebook";
          bot = {
            username = "facebookbot";
            displayname = "Facebook bridge bot";
          };
          address = "http://localhost:${toString config.services.mautrix-bridges.facebook.port}";
          port = config.services.mautrix-bridges.facebook.port;
        };
        network = {
          mode = "facebook";
        };
        database = {
          type = "postgres";
          uri = "postgresql:///mautrix-facebook?host=/run/postgresql";
        };
        encryption = {
          allow = true;
          default = true;
          require = false;
        };
        bridge = {
          permissions = {
            "*" = "relay";
            ${config.services.mautrix-bridges.homeserverDomain} = "user";
            "@t0psh31f:${config.services.mautrix-bridges.homeserverDomain}" = "admin";
          };
        };
      };
    };

    # ============================================================================
    # CONTAINER-BASED SERVICES (No native NixOS modules yet)
    # ============================================================================

    virtualisation = {
      podman.enable = mkIf (
        config.services.mautrix-bridges.slack.enable
        || config.services.mautrix-bridges.googlechat.enable
        || config.services.mautrix-bridges.twitter.enable
        || config.services.mautrix-bridges.gmessages.enable
        || config.services.mautrix-bridges.gvoice.enable
        || config.services.mautrix-bridges.linkedin.enable
      ) true;

      oci-containers = {
        backend = mkIf (
          config.services.mautrix-bridges.slack.enable
          || config.services.mautrix-bridges.googlechat.enable
          || config.services.mautrix-bridges.twitter.enable
          || config.services.mautrix-bridges.gmessages.enable
          || config.services.mautrix-bridges.gvoice.enable
          || config.services.mautrix-bridges.linkedin.enable
        ) "podman";

        containers = mkMerge [
          (mkIf config.services.mautrix-bridges.slack.enable {
            mautrix-slack = {
              image = "dock.mau.dev/mautrix/slack:latest";
              ports = [ "${toString config.services.mautrix-bridges.slack.port}:29335" ];
              volumes = [
                "/var/lib/mautrix-slack:/data"
              ];
              environment = {
                TZ = "America/Los_Angeles";
              };
            };
          })

          (mkIf config.services.mautrix-bridges.googlechat.enable {
            mautrix-googlechat = {
              image = "dock.mau.dev/mautrix/googlechat:latest";
              ports = [ "${toString config.services.mautrix-bridges.googlechat.port}:29320" ];
              volumes = [
                "/var/lib/mautrix-googlechat:/data"
              ];
              environment = {
                TZ = "America/Los_Angeles";
              };
            };
          })

          (mkIf config.services.mautrix-bridges.twitter.enable {
            mautrix-twitter = {
              image = "dock.mau.dev/mautrix/twitter:latest";
              ports = [ "${toString config.services.mautrix-bridges.twitter.port}:8080" ];
              volumes = [
                "/var/lib/mautrix-twitter:/data"
              ];
              environment = {
                TZ = "America/Los_Angeles";
              };
            };
          })

          (mkIf config.services.mautrix-bridges.gmessages.enable {
            mautrix-gmessages = {
              image = "dock.mau.dev/mautrix/gmessages:latest";
              ports = [ "${toString config.services.mautrix-bridges.gmessages.port}:29336" ];
              volumes = [
                "/var/lib/mautrix-gmessages:/data"
              ];
              environment = {
                TZ = "America/Los_Angeles";
              };
            };
          })

          (mkIf config.services.mautrix-bridges.gvoice.enable {
            mautrix-gvoice = {
              image = "dock.mau.dev/mautrix/gvoice:latest";
              ports = [ "${toString config.services.mautrix-bridges.gvoice.port}:29337" ];
              volumes = [
                "/var/lib/mautrix-gvoice:/data"
              ];
              environment = {
                TZ = "America/Los_Angeles";
              };
            };
          })

          (mkIf config.services.mautrix-bridges.linkedin.enable {
            mautrix-linkedin = {
              image = "dock.mau.dev/mautrix/linkedin:latest";
              ports = [ "${toString config.services.mautrix-bridges.linkedin.port}:29338" ];
              volumes = [
                "/var/lib/mautrix-linkedin:/data"
              ];
              environment = {
                TZ = "America/Los_Angeles";
              };
            };
          })
        ];
      };
    };

    # ============================================================================
    # POSTGRESQL DATABASES
    # ============================================================================

    services.postgresql = {
      enable = true;
      ensureDatabases =
        (optional config.services.mautrix-bridges.telegram.enable "mautrix-telegram")
        ++ (optional config.services.mautrix-bridges.whatsapp.enable "mautrix-whatsapp")
        ++ (optional config.services.mautrix-bridges.signal.enable "mautrix-signal")
        ++ (optional config.services.mautrix-bridges.discord.enable "mautrix-discord")
        ++ (optional config.services.mautrix-bridges.instagram.enable "mautrix-instagram")
        ++ (optional config.services.mautrix-bridges.facebook.enable "mautrix-facebook");

      ensureUsers =
        (optional config.services.mautrix-bridges.telegram.enable {
          name = "mautrix-telegram";
          ensureDBOwnership = true;
        })
        ++ (optional config.services.mautrix-bridges.whatsapp.enable {
          name = "mautrix-whatsapp";
          ensureDBOwnership = true;
        })
        ++ (optional config.services.mautrix-bridges.signal.enable {
          name = "mautrix-signal";
          ensureDBOwnership = true;
        })
        ++ (optional config.services.mautrix-bridges.discord.enable {
          name = "mautrix-discord";
          ensureDBOwnership = true;
        })
        ++ (optional config.services.mautrix-bridges.instagram.enable {
          name = "mautrix-meta-instagram";
        })
        ++ (optional config.services.mautrix-bridges.facebook.enable {
          name = "mautrix-meta-facebook";
        });
    };

    # Create data directories for container-based bridges
    systemd.tmpfiles.rules =
      (optional config.services.mautrix-bridges.slack.enable "d /var/lib/mautrix-slack 0755 root root -")
      ++ (optional config.services.mautrix-bridges.googlechat.enable "d /var/lib/mautrix-googlechat 0755 root root -")
      ++ (optional config.services.mautrix-bridges.twitter.enable "d /var/lib/mautrix-twitter 0755 root root -")
      ++ (optional config.services.mautrix-bridges.gmessages.enable "d /var/lib/mautrix-gmessages 0755 root root -")
      ++ (optional config.services.mautrix-bridges.gvoice.enable "d /var/lib/mautrix-gvoice 0755 root root -")
      ++ (optional config.services.mautrix-bridges.linkedin.enable "d /var/lib/mautrix-linkedin 0755 root root -");

    # Ensure Matrix bridges data is persisted
    environment.persistence."/persist" =
      mkIf
        (
          config.services.mautrix-bridges.enable
          && (config.layers.layer-10.system.config.impermanence.enable or false)
        )
        {
          directories = [
            "/var/lib/mautrix-telegram"
            "/var/lib/mautrix-whatsapp"
            "/var/lib/mautrix-signal"
            "/var/lib/mautrix-discord"
          ]
          ++ (optional config.services.mautrix-bridges.instagram.enable "/var/lib/mautrix-meta-instagram")
          ++ (optional config.services.mautrix-bridges.facebook.enable "/var/lib/mautrix-meta-facebook")
          ++ (optional config.services.mautrix-bridges.slack.enable "/var/lib/mautrix-slack")
          ++ (optional config.services.mautrix-bridges.googlechat.enable "/var/lib/mautrix-googlechat")
          ++ (optional config.services.mautrix-bridges.twitter.enable "/var/lib/mautrix-twitter")
          ++ (optional config.services.mautrix-bridges.gmessages.enable "/var/lib/mautrix-gmessages")
          ++ (optional config.services.mautrix-bridges.gvoice.enable "/var/lib/mautrix-gvoice")
          ++ (optional config.services.mautrix-bridges.linkedin.enable "/var/lib/mautrix-linkedin");
        };
  };
}
