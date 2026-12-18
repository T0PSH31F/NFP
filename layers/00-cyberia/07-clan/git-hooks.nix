# Git Pre-commit & Pre-push Hooks
#
# treefmt runs in --fail-on-change (lint) mode — it CHECKS formatting but
# never auto-rewrites files during a commit. This prevents the hook from
# mass-reformatting unrelated files mid-commit and forcing --no-verify bypasses.
#
# For deliberate formatting: run `nix fmt` manually.
# init.sh also runs `nix fmt -- --fail-on-change` as step [2/5].
#
# Fast nix eval of both machine toplevels guards pre-push.
{ inputs, ... }:
{
  perSystem =
    {
      pkgs,
      system,
      config,
      ...
    }:
    {
      checks.pre-commit-check = inputs.git-hooks-nix.lib.${system}.run {
        src = ../../../.;
        hooks = {
          treefmt = {
            enable = true;
            # Cap Go worker count & Rayon threads so nixf-diagnose doesn't hit
            # RLIMIT_NPROC/WouldBlock inside parallel Nix build sandboxes.
            package = pkgs.symlinkJoin {
              name = "treefmt-bounded";
              paths = [ config.treefmt.build.wrapper ];
              nativeBuildInputs = [ pkgs.makeWrapper ];
              postBuild = ''
                wrapProgram $out/bin/treefmt \
                  --set GOMAXPROCS 2 \
                  --set RAYON_NUM_THREADS 2
              '';
            };
            # --fail-on-change: lint mode — exits non-zero if any file would be
            # reformatted, without modifying files. Prevents silent mass-reformat
            # of the entire project tree on every commit.
            settings.fail-on-change = true;
          };
          nix-eval-toplevels = {
            enable = true;
            name = "Fast nix eval of machine toplevels";
            entry = "${toString (
              pkgs.writeShellScript "nix-eval-toplevels" ''
                #!/usr/bin/env bash
                set -euo pipefail
                nix eval --raw .#nixosConfigurations.luffy.config.system.build.toplevel.drvPath > /dev/null
                nix eval --raw .#nixosConfigurations.sanji.config.system.build.toplevel.drvPath > /dev/null
                # nami dropped 2026-10-15; z0r0 retired 2026-12-11 (moved to
                # archive/machines/) — evaluating them fails and blocks pre-push.
              ''
            )}";
            stages = [ "pre-push" ];
            pass_filenames = false;
          };
        };
      };
    };
}
