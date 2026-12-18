{ mkDendriticModule, ... }:
{
  imports = [
    (mkDendriticModule "aifiles-pipeline" ./aifiles-pipeline.nix)
    (mkDendriticModule "copyparty" ./copyparty.nix)
    (mkDendriticModule "databases" ./databases.nix)
    (mkDendriticModule "filebrowser" ./filebrowser.nix)
    (mkDendriticModule "grocy" ./grocy.nix)
    (mkDendriticModule "harmonia" ./harmonia.nix)
    (mkDendriticModule "mealie" ./mealie.nix)
    (mkDendriticModule "penpot" ./penpot.nix)
    (mkDendriticModule "postgresql-vectordb" ./postgresql-vectordb.nix)
    (mkDendriticModule "restic-backups" ./restic-backups.nix)
    (mkDendriticModule "storage-backups" ./storage-backups.nix)
    (mkDendriticModule "storage-nas" ./storage-nas.nix)
    (mkDendriticModule "storage-organizer" ./storage-organizer.nix)
    (mkDendriticModule "syncthing" ./syncthing.nix)
    (mkDendriticModule "vaultwarden" ./vaultwarden.nix)
  ];
}
