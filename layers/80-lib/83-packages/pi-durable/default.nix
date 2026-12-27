{
  lib,
  buildNpmPackage,
  nodejs_22,
}:

buildNpmPackage {
  pname = "nfp-pi-durable";
  version = "2.0.0";

  src = lib.cleanSource ./.;

  nodejs = nodejs_22;

  # Compute/update via: nix run nixpkgs#prefetch-npm-deps -- layers/80-lib/83-packages/pi-durable/package-lock.json
  npmDepsHash = "sha256-McLGpzx3nqvxDA/46uxokGte2oKQLyvGRoeDvaasycU=";

  npmBuildScript = "build";

  # Ensure runtime node_modules (including @earendil-works/pi-durable) remain available
  installPhase = ''
    runHook preInstall
    mkdir -p "$out/lib/nfp-pi-durable" "$out/bin"
    cp -r dist node_modules package.json "$out/lib/nfp-pi-durable/"
    cat > "$out/bin/nfp-pi-durable" <<EOF
    #!/bin/sh
    exec ${nodejs_22}/bin/node "$out/lib/nfp-pi-durable/dist/src/index.js" "\$@"
    EOF
    chmod +x "$out/bin/nfp-pi-durable"
    runHook postInstall
  '';

  meta = with lib; {
    description = "NFP declarative @earendil-works/pi-durable (MIT TypeScript) 24/7 execution kernel";
    license = licenses.mit;
    platforms = platforms.linux;
    mainProgram = "nfp-pi-durable";
  };
}
