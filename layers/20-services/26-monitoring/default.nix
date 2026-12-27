{ mkDendriticModule, ... }:
{
  imports = [
    (mkDendriticModule "alertmanager-ntfy" ./alertmanager-ntfy.nix)
    (mkDendriticModule "disk-health" ./disk-health.nix)
    (mkDendriticModule "fleet-healthcheck" ./fleet-healthcheck.nix)
    (mkDendriticModule "glances" ./glances.nix)
    (mkDendriticModule "homarr" ./homarr.nix)
    (mkDendriticModule "homepage-dashboard" ./homepage-dashboard.nix)
    (mkDendriticModule "langfuse" ./langfuse.nix)
    (mkDendriticModule "monitoring" ./monitoring.nix)
    (mkDendriticModule "netdata" ./netdata.nix)
    (mkDendriticModule "ntfy-sh" ./ntfy-sh.nix)
    (mkDendriticModule "telemetry" ./telemetry.nix)
  ];
}
