{ ... }:
{
  imports = [
    ./agentaflow-gateway.nix
    ./home-assistant.nix
    ./medusa.nix
    ./n8n.nix
    ./searxng.nix
  ];
}
