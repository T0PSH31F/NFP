{ ... }:
{
  imports = [
    ./agentaflow-gateway.nix
    ./home-assistant.nix
    ./medusa.nix
    ./n8n.nix
    ./oci-retry.nix
    ./searxng.nix
  ];
}
