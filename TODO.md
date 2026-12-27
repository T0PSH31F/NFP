# NFP Shared Todo List
> Repository-local tasks for `/home/t0psh31f/Clan/NFP`. Aggregated into `rofi-todo`, `nfp-todo-web` (`127.0.0.1:8765`), and `nfp-todo` MCP.

## Erik

## Hermes
- [x] [SAFE-AUTO] Decompose NFP LLM gateway refactor (Layer 78 + agent targets): ExtremeRouter sole gateway, remove Kong, deprecate FreeLLM, cascade combos, headroom, update harness base URLs, verify init/statix/deadnix
  - ✅ [Verified]: Refactored Layer 78 & harness targets; ExtremeRouter live on luffy (`:20128`).

## Pi
- [>] @pi Deploy evaluated NFP updates & Nod Flatpak to sanji workstation (tsk-557844d5) [🔎 READY-FOR-REVIEW] ([Report](file:///home/t0psh31f/Notes/EverOS/reports/2026-12-20-pi-pi-deploy-evaluated-nfp-updates-nod-flatpak-to-s.md))

## OpenCode

## Claude

## Antigravity
- [ ] @agy Finish `/storage` repair, back up `z0r0` home data to `/storage`, transfer `luffy` install to the 1TB NVMe, free the 500GB NVMe, and move/enable `franky` (`layers/00-cyberia/07-clan/staged/machines/franky/` -> `machines/franky/`)
- [ ] @agy Finish Matrix server and Mautrix bridges setup with `wrighterik77@gmail.com` accounts
  - [ ] Verify Synapse auth & bridge bot configuration for `wrighterik77@gmail.com` across WhatsApp, Signal, Telegram, Discord, Instagram, and Facebook
  - [ ] Pair and verify each active Mautrix bridge in Matrix (`@whatsappbot`, `@signalbot`, `@telegrambot`, `@discordbot`, `@instagrambot`, `@facebookbot`) and confirm live sync in the HUD Left Panel
- [ ] @agy Integrate Vaultwarden with MCP & Brave browser extensions for auto-saving generated APIs/passwords, quick ingestion shortcuts, and autofill
  - [ ] Expose/wire Vaultwarden (`https://vault.lovelain.lol` + `bw` CLI) via an NFP MCP server so agents can store generated API keys/passwords directly
  - [ ] Configure Brave/Bitwarden extension (`nngceckbapebfimnlniiiahkandclblb`) + global keyboard/HUD shortcut for fast vault ingestion and autofill
- [ ] @agy Install Nostr client and primary crypto wallet with MCP integration
  - [ ] Select and declaratively install Nostr client + primary crypto wallet packages in NFP
  - [ ] Wire Nostr / wallet MCP tools into NFP `server-catalog.nix` and test HUD/agent access
- [ ] @agy Set up `lovelain.lol` & `agentaflow.space` as standalone project folders + Nix flakes imported into NFP
  - [ ] Extract `lovelain.lol` into its own project folder + `flake.nix` and import into NFP; implement Nostr integration, Linktree, blog, guides, webstore, paid tiered membership (media servers) + free commenting/checkout
  - [ ] Extract `agentaflow.space` into its own project folder + `flake.nix` and import into NFP
- [ ] @agy Execute 6-phase `/storage` drive replacement, MD5 tree reconstruction, multimodal organizer, and declarative backups per ~/Notes/EverOS/agy-storage-repair-mission.md
  - [ ] Phase 1: Btrfs `/storage` 2TB Toshiba -> 1TB drive swap, scrub, and 1TB Samsung SMART evaluation (`luffy`)
  - [ ] Phase 2: Zero-download `gdrive` MD5 cross-reference, tree reconstruction (`/storage/_Reconstructed`), selective delta sync, and dedupe
  - [ ] Phase 3: `/storage` flat TLD reorganization with Atomic Bundle Guard, Calibre book import, and legacy dump cleanup
  - [ ] Phase 4: Build hybrid deterministic + multimodal abliterated local AI organizer (`sanji` 6GB VRAM bulk -> `luffy` timer daemon + SQLite `--undo` ledger)
    - [ ] Dial back `storage-organizer-reconcile.timer` (`00,06,12,18:00:00` -> daily/weekly) in `layers/20-services/25-data/storage-organizer.nix` once manual sorting settles
  - [ ] Phase 5: Declarative NixOS `compress=zstd:3`, Buffalo NAS mounts/SFTP, `chopper` Syncthing, and tiered `restic` -> Buffalo + single 5TB `gdrive` backups
  - [ ] Phase 6: Verify `restic check --read-data-subset=5%`, test restores to `/tmp`, and generate safe legacy Drive cleanup manifest
  - 💬 [Erik]: There's no way this was completed as I still haven't had to replace the hard drive.
- [>] @agy Update `README.md` and docs to current NFP state and deploy newly generated Nano Banana 3 `.gif`, `.png`, and `.ico` machine assets
  - [x] Audit NFP layers/services/machines and update `README.md` + layer docs
  - [ ] Wire newly generated Nano Banana 3 `.gif`, `.png`, and `.ico` assets across hosts/dashboards/docs
- [ ] @agy Implement daily 12 PM multi-voice GLaDOS round-up cron job + Obsidian `/Notes/Daily-Review` reports with voting/comments
  - [ ] Build 12:00 PM timer/cron job cycling custom voices (GLaDOS, Jarvis, Paimon, Roll Casket, Prinny) to announce daily takeaways
  - [ ] Automate daily research (GitHub repos/skills/MCPs vs current stack, headline news, today todos/unblocks, urgent emails/notifications/agent reviews)
  - [ ] Write full reports to `/Notes/Daily-Review/{date}{title}.md` with links, citations, images, structured tables, Obsidian section up/down-vote controls, and comment feedback loop

## Ideas
