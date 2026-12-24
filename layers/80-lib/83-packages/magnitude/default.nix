{
  lib,
  stdenv,
  fetchurl,
  autoPatchelfHook,
  makeWrapper,
}:

let
  version = "0.3.47";
  icnNativeBuild = "0.1.0+src.dfd806ca36ea5357a7597548";

  cliOnlySrc = fetchurl {
    url = "https://github.com/magnitudedev/magnitude/releases/download/%40magnitudedev/cli%40${version}/magnitude-cli-only-linux-x64-gnu.tar.gz";
    hash = "sha256-SLuN+jFfzbH5HWtpH86PS/cj4HC24FWhxXDD0myZbvg=";
  };

  icnBaseSrc = fetchurl {
    url = "https://github.com/magnitudedev/magnitude/releases/download/%40magnitudedev/cli%40${version}/magnitude-icn-base-linux-x64-gnu.tar.gz";
    hash = "sha256-rJmigN0lEFWGWC0RcHrj3Iv3P0dHTwM5kCo5mZnv338=";
  };
in
stdenv.mkDerivation {
  pname = "magnitude";
  inherit version;

  dontUnpack = true;
  dontStrip = true;

  nativeBuildInputs = [
    autoPatchelfHook
    makeWrapper
  ];

  buildInputs = [
    stdenv.cc.cc.lib
  ];

  installPhase = ''
    runHook preInstall

    mkdir -p "$out/bin" "$out/lib/magnitude/cli/${version}" "$out/lib/magnitude/icn"
    tar -xzf "${cliOnlySrc}" -C "$out/lib/magnitude/cli/${version}"
    tar -xzf "${icnBaseSrc}" -C "$out/lib/magnitude/icn"

    chmod 0755 \
      "$out/lib/magnitude/cli/${version}/magnitude" \
      "$out/lib/magnitude/cli/${version}/magnitude-service" \
      "$out/lib/magnitude/cli/${version}/magnitude-command" \
      "$out/lib/magnitude/icn/bin/magnitude-inference"

    printf '{"schemaVersion":1,"nativeBuild":"%s"}\n' "${icnNativeBuild}" \
      > "$out/lib/magnitude/icn/installation.json"

    makeWrapper "$out/lib/magnitude/cli/${version}/magnitude" "$out/bin/magnitude" \
      --set MAGNITUDE_NATIVE_HOST "$out/lib/magnitude/cli/${version}/desktop-host.node" \
      --set MAGNITUDE_ICN_PATH "$out/lib/magnitude/icn/installation.json" \
      --prefix LD_LIBRARY_PATH : "/run/opengl-driver/lib:$out/lib/magnitude/icn/runtime"

    makeWrapper "$out/lib/magnitude/cli/${version}/magnitude-service" "$out/bin/magnitude-service" \
      --set MAGNITUDE_NATIVE_HOST "$out/lib/magnitude/cli/${version}/desktop-host.node" \
      --set MAGNITUDE_ICN_PATH "$out/lib/magnitude/icn/installation.json" \
      --prefix LD_LIBRARY_PATH : "/run/opengl-driver/lib:$out/lib/magnitude/icn/runtime"

    ln -s magnitude "$out/bin/magnitude-cli"

    runHook postInstall
  '';

  meta = with lib; {
    description = "Magnitude local inference engine, headless server (magnitude serve), and CLI";
    homepage = "https://github.com/magnitudedev/magnitude";
    license = licenses.asl20;
    mainProgram = "magnitude";
    platforms = [ "x86_64-linux" ];
  };
}
