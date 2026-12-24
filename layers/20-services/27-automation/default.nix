{ ... }:
{
  imports = [
    ./agentaflow-gateway.nix
    ./artex.nix
    ./home-assistant.nix
    ./medusa.nix
    ./n8n.nix
    ./oci-retry.nix
    ./searxng.nix
  ];
}
