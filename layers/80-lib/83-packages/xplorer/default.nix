{
  lib,
  appimageTools,
  fetchurl,
}:

let
  pname = "xplorer";
  version = "0.99.1";

  src = fetchurl {
    url = "https://github.com/kimlimjustin/xplorer/releases/download/v1.0.0-alpha.1/Xplorer_${version}_amd64.AppImage";
    hash = "sha256-7p28Cr2yhMFLVMbPIUKyxrhVFz6Ag7HZgRkJaw0nAQ0=";
  };

  appimageContents = appimageTools.extract {
    inherit pname version src;
  };
in
appimageTools.wrapType2 {
  inherit pname version src;

  extraPkgs =
    pkgs: with pkgs; [
      gtk3
      webkitgtk_4_1
      libsoup_3
      glib-networking
    ];

  extraInstallCommands = ''
    for f in ${appimageContents}/*.desktop; do
      if [ -f "$f" ]; then
        install -Dm444 "$f" "$out/share/applications/xplorer.desktop"
      fi
    done

    if [ -d "${appimageContents}/usr/share/icons" ]; then
      mkdir -p "$out/share/icons"
      cp -r "${appimageContents}/usr/share/icons/." "$out/share/icons/"
    fi
  '';

  meta = with lib; {
    description = "Customizable, modern file manager built with Tauri";
    homepage = "https://github.com/kimlimjustin/xplorer";
    license = licenses.asl20;
    mainProgram = "xplorer";
    platforms = [ "x86_64-linux" ];
  };
}
