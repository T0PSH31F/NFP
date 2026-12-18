{
  config,
  lib,
  pkgs,
  ...
}:
with lib;
{
  options.layers.layer-20.services.config.avahi = {
    enable = mkEnableOption "Avahi mDNS/DNS-SD daemon for local hostname resolution";
  };

  config = mkIf config.layers.layer-20.services.config.avahi.enable {
    # Enable Avahi daemon for mDNS (Zeroconf)
    services.avahi = {
      enable = true;

      # Allow hostname resolution without .local suffix
      nssmdns4 = true;
      nssmdns6 = true;

      settings = {
        server = {
          allow-interfaces = [
            "wlp0s20f3" # WiFi
            "enp0s31f6" # Ethernet
            "tailscale0" # Tailscale VPN
          ];
          use-ipv4 = true;
          use-ipv6 = true;
          check-response-ttl = false;
          use-iff-running = false;
        };

        publish = {
          disable-publishing = false;
          disable-user-service-publishing = false;
          publish-addresses = true;
          publish-domain = true;
          publish-hinfo = true;
          publish-workstation = true;
          publish-aaaa-on-ipv4 = true;
          publish-a-on-ipv6 = true;
        };
      };
    };

    # Open firewall for mDNS
    networking.firewall.allowedUDPPorts = [ 5353 ]; # mDNS

    # Install Avahi utilities
    environment.systemPackages = with pkgs; [
      avahi # avahi-browse, avahi-resolve, etc.
    ];
  };
}
