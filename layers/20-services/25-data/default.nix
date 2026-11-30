{ mkDendriticModule, ... }:
{
  imports = [
    (mkDendriticModule "databases" ./databases.nix)
    (mkDendriticModule "filebrowser" ./filebrowser.nix)
    (mkDendriticModule "harmonia" ./harmonia.nix)
    (mkDendriticModule "postgresql-vectordb" ./postgresql-vectordb.nix)
    (mkDendriticModule "restic-backups" ./restic-backups.nix)
    (mkDendriticModule "storage-nas" ./storage-nas.nix)
    (mkDendriticModule "storage-organizer" ./storage-organizer.nix)
    (mkDendriticModule "syncthing" ./syncthing.nix)
    (mkDendriticModule "vaultwarden" ./vaultwarden.nix)
  ];
}
