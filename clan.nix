_:
let
  machinesInventory = {
    # RETIRED (2026-12-11): z0r0 decommissioned — hardware parts (i9-9980XE, 64GB RAM,
    # 1TB NVMe) transferred into upgraded luffy. Archived in archive/machines/z0r0.

    # STAGED / DISABLED: franky — leftover pre-upgrade luffy chassis
    # (Intel i7-9700F, Gigabyte B365M, 24GB RAM). Stored in staged/machines/franky/
    # so clan-core does not auto-discover it until ready. Move to machines/franky/
    # and uncomment here + in `machines` below only after /storage repair + z0r0 home
    # backup + luffy 1TB NVMe transfer frees the 500GB NVMe and hardware is hooked up.
    # franky = {
    #   tags = [ "server" "intel-9th-gen" ];
    #   deploy.targetHost = "root@<franky-tailnet-or-lan-ip>";
    # };

    # LUFFY — Upgraded X299 Homelab server + AI Router + local GUI desktop
    # Hardware: Intel i9-9980XE (36 threads), 62 GiB RAM, Quadro P620, 6TB /Vegapunk_Records Btrfs pool
    # Always-on services: ExtremeRouter, OmniRoute, brain-service, Honcho, Matrix, Navidrome/slskd, n8n, Kavita, nixarr
    # Desktop: retains local Noctalia-Hyprland GUI via desktop tag (hybrid server+desktop)
    luffy = {
      tags = [
        "server"
        "homelab"
        "desktop"
        "development"
        "ai-agent"
        "ai-server"
        "pkb-node"
        "gpu-compute"
        "cache-server"
        "media"
        "network-router"
        "intel-9th-gen"
      ];
      deploy.targetHost = "root@100.64.0.3"; # Tailnet (LAN fallback 192.168.1.54)
    };

    # SANJI — Dell Precision 7680 (desktop workstation, control-plane, local inference, agent orchestrator)
    # Always-on services: Kong, Omniroute, FreeLLMAPI, FreeLLMPool, Ollama, Polyfloor
    sanji = {
      tags = [
        "desktop"
        "workstation"
        "laptop"
        "gaming"
        "development"
        "intel-13th-gen"
        "gpu-compute"
        "ai-agent"
        "ai-router"
        "ai-inference"
        "agent-orchestrator"
      ];
      deploy.targetHost = "root@100.64.0.6"; # Tailnet node (LAN fallback 192.168.1.68)
    };
  };
in
{
  imports = [
    # ./clan-service-layers/default.nix # Removed due to class mismatch (clan.service vs clan)
  ];

  meta.name = "NFP";

  inventory = {
    machines = machinesInventory;
    instances = {
      wifi = {
        module = {
          name = "wifi";
          input = "clan-core";
        };
        roles.default.machines = {
          sanji = {
            settings = {
              networks.home = {
                enable = true;
                autoConnect = true;
                keyMgmt = "wpa-psk";
              };
            };
          };
        };
      };

      nix-cache = {
        module = {
          name = "nix-cache";
          input = "self";
        };
        roles.server.machines.luffy = { };
      };

      matrix-synapse = {
        module = {
          name = "matrix-synapse";
          input = "self";
        };
        roles.default.machines = {
          luffy = {
            settings = {
              server_tld = "matrix.lovelain.lol";
              app_domain = "element.lovelain.lol";
              acmeEmail = "admin@lovelain.duckdns.org";
              users.t0psh31f = {
                admin = true;
              };
              users.hermes = {
                admin = false;
              };
            };
          };
        };
      };

    };
  };

  # Tags-as-data: ALL layers + tag profiles imported unconditionally.
  # Tags control enablement via lib.mkIf guards, not import-site control flow.
  machines = {
    luffy = {
      machine.tags = machinesInventory.luffy.tags;
      imports = [
        ./machines/luffy/default.nix
        ./all-layers.nix
        (
          {
            inputs,
            pkgs,
            lib,
            ...
          }:
          {
            # nixarr-py rebuild: nixarr/lib/nixarr-py/python-deps.nix keys a
            # Jellyfin OpenAPI-spec hash table that stops at 10.11.11, but
            # current nixpkgs ships jellyfin 12.2. Every nixarr settings-sync
            # unit (prowlarr, radarr, sonarr, …) forces nixarr-py, so luffy
            # fails to evaluate with `attribute '"12.2"' missing`.
            #
            # jellyfin-py is only a generated API client for Jellyfin<->radarr
            # app-config mapping, so building it against the newest spec nixarr
            # actually hashes (10.11.11) is safe. The real Jellyfin *server*
            # stays at 12.2 — only the API-client input spec is pinned back.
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
          }
        )
      ];
    };

    sanji = {
      machine.tags = machinesInventory.sanji.tags;
      imports = [
        ./machines/sanji/default.nix
        ./all-layers.nix
      ];
    };
  };
}
