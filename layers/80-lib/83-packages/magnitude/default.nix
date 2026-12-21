{
  lib,
  stdenv,
  fetchurl,
  autoPatchelfHook,
  makeWrapper,
}:

let
  version = "0.3.41";

  acnSrc = fetchurl {
    url = "https://github.com/magnitudedev/magnitude/releases/download/%40magnitudedev/cli%40${version}/magnitude-acn-linux-x64-gnu.tar.gz";
    hash = "sha256-etjVoT5yDpy1K0AFYUE7uhdL3cbalIO2vsvOY5F8AWA=";
  };

  cliSrc = fetchurl {
    url = "https://github.com/magnitudedev/magnitude/releases/download/%40magnitudedev/cli%40${version}/magnitude-cli-linux-x64-gnu.tar.gz";
    hash = "sha256-YAUBcbwNDsEcHyGYF4JdwBGSzq3/WmF1QBcb6T04xx0=";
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

    mkdir -p "$out/bin"
    tar -xzf "${acnSrc}" -C "$out"
    tar -xzf "${cliSrc}" -C "$out"
    chmod 0755 "$out/bin/magnitude-service" "$out/bin/magnitude-cli"
    ln -s magnitude-cli "$out/bin/magnitude"

    wrapProgram "$out/bin/magnitude-service" \
      --prefix LD_LIBRARY_PATH : "/run/opengl-driver/lib"
    wrapProgram "$out/bin/magnitude-cli" \
      --prefix LD_LIBRARY_PATH : "/run/opengl-driver/lib"

    runHook postInstall
  '';

  meta = with lib; {
    description = "Magnitude ACN (Agent Control Node) local inference service and CLI";
    homepage = "https://github.com/magnitudedev/magnitude";
    license = licenses.asl20;
    mainProgram = "magnitude";
    platforms = [ "x86_64-linux" ];
  };
}
