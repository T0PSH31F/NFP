_:

{
  virtualisation.oci-containers.containers = {

    sim-studio-ui = {
      image = "ghcr.io/simstudioai/simstudio@sha256:a96bec26e7bca9d125fe6d03e3030082cf97d074fae5b6a0387a44c591e1d1e1";
      ports = [ "32790:3000" ];
    };

    spacedrive = {
      image = "ghcr.io/spacedriveapp/spacedrive/server@sha256:fd3bc896f3a5b8e429e008cedde361d6b9468c48d8c81996fdb1d99e90e0837b";
      ports = [
        "32768:7373"
        "32769:8080"
      ];
      volumes = [ "/var/lib/spacedrive:/data" ];
      environment = {
        SD_AUTH = "disabled";
      };
    };

    # Removed: homepage-dashboard
    # Replaced by the declarative NixOS native service at port 3007.
    # Caddy now reverse-proxies lovelain.duckdns.org → localhost:3007.
  };

  systemd.tmpfiles.rules = [
    "d /var/lib/spacedrive 0755 root root -"
  ];
}
