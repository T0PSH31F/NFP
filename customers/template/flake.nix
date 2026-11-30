{
  description = "Jarvis Enterprise Customer Fleet Template (imports NFP jarvis-core)";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    jarvis-core.url = "github:T0PSH31F/NFP";
  };

  outputs =
    {
      nixpkgs,
      jarvis-core,
      ...
    }:
    {
      nixosConfigurations.customer-node = nixpkgs.lib.nixosSystem {
        system = "x86_64-linux";
        modules = [
          jarvis-core.nixosModules.default
          ./configuration.nix
        ];
      };
    };
}
