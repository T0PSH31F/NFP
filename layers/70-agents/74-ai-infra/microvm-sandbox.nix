# Tier: 74-ai-infra
# Module: microvm-sandbox.nix
# Purpose: Opt-in high-isolation luffy-only Firecracker / Cloud Hypervisor MicroVM sandbox
#          profile (Amendment 3: disabled by default in NFP Phase 1; flagship in Repo 2).
# Option Path: layers.layer-74.ai-infra.microvm-sandbox
# Enabling Host: luffy (opt-in KVM only)
{
  config,
  lib,
  pkgs,
  ...
}:
let
  cfg = config.layers.layer-74.ai-infra.microvm-sandbox;
in
{
  options.layers.layer-74.ai-infra.microvm-sandbox = {
    enable = lib.mkEnableOption "Opt-in high-isolation KVM MicroVM execution sandbox (luffy only)";

    hypervisor = lib.mkOption {
      type = lib.types.enum [
        "cloud-hypervisor"
        "firecracker"
        "qemu"
      ];
      default = "cloud-hypervisor";
      description = "MicroVM hypervisor backend sharing host /nix/store read-only via virtio-fs";
    };

    vcpu = lib.mkOption {
      type = lib.types.int;
      default = 2;
      description = "vCPUs allocated to each disposable execution microVM";
    };

    memMiB = lib.mkOption {
      type = lib.types.int;
      default = 1024;
      description = "RAM in MiB allocated to each disposable execution microVM";
    };

    credentialProxyPort = lib.mkOption {
      type = lib.types.port;
      default = 8115;
      description = "Host-side credential injection proxy port reachable over vsock/tap bridge";
    };
  };

  config = lib.mkIf cfg.enable {
    assertions = [
      {
        assertion = config.networking.hostName == "luffy";
        message = "microvm-sandbox opt-in high-isolation profile is restricted to luffy (Amendment 3)";
      }
    ];

    environment.systemPackages = [
      pkgs.cloud-hypervisor
      pkgs.virtiofsd
    ];

    # Declarative profile manifest consumed by Repo 2 / KVM runner
    environment.etc."agent-sandbox/microvm-profile.json".text = builtins.toJSON {
      inherit (cfg) hypervisor;
      inherit (cfg) vcpu;
      mem_mib = cfg.memMiB;
      nix_store_share = {
        proto = "virtiofs";
        source = "/nix/store";
        mount_point = "/nix/store";
        read_only = true;
      };
      host_secrets_mounted = false;
      egress_policy = "default-deny";
      credential_proxy_port = cfg.credentialProxyPort;
    };
  };
}
