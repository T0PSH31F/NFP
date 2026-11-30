{ ... }:
{
  networking.hostName = "jarvis-customer";

  jarvis = {
    enable = true;
    customerName = "Acme Corp";
    deploymentTarget = "bare-metal";
    branding = {
      enable = true;
      productName = "Acme AI Manager";
      primaryColor = "#0A2540";
      supportContact = "help@acmecorp.com";
      personaName = "Acme Concierge";
    };
    pwa.enable = true;
    core.enable = true;
    harness.enable = true;
    sandbox.enable = true;
  };
}
