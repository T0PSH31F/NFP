#!/usr/bin/env python3
"""
Phase 3 UI, Anti-Slop, WCAG AA Contrast & Zero-Deletion Consolidation Verification.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[4]
UI_DIR = REPO_ROOT / "layers/70-agents/77-dash-desk-ui/command_center_ui"


def _rel_luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4))
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b)]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast_ratio(c1: str, c2: str) -> float:
    l1, l2 = sorted((_rel_luminance(c1), _rel_luminance(c2)), reverse=True)
    return (l1 + 0.05) / (l2 + 0.05)


class TestCommandCenterUiAndConsolidation(unittest.TestCase):
    def test_five_consolidated_views_and_modern_a11y_markup(self) -> None:
        html = (UI_DIR / "index.html").read_text(encoding="utf-8")
        css = (UI_DIR / "app.css").read_text(encoding="utf-8")
        js = (UI_DIR / "app.js").read_text(encoding="utf-8")

        # 5 consolidated views present
        for panel_id in (
            'id="panel-inbox"',
            'id="panel-approvals"',
            'id="panel-orchestration"',
            'id="panel-governance"',
            'id="panel-memory"',
        ):
            self.assertIn(panel_id, html)

        # Complements herdr without duplicating PTYs
        self.assertIn("Active herdr", html)
        self.assertIn("herdr", js)

        # Modern Web Guidance: semantic landmarks, skip link, accessible tabs, native <dialog>
        self.assertIn('<html lang="en"', html)
        self.assertIn('class="skip-link"', html)
        self.assertIn('role="tablist"', html)
        self.assertIn('hidden="until-found"', html)
        self.assertIn('beforematch', js)
        self.assertIn('<dialog id="preview-dialog"', html)
        self.assertIn('<dialog id="pause-dialog"', html)
        self.assertIn('<dialog id="kyc-dialog"', html)
        # Native <dialog> MUST NOT carry redundant role="dialog" or aria-modal
        self.assertNotIn('role="dialog"', html)
        self.assertNotIn("aria-modal", html)
        # Focus indicator & overscroll containment
        self.assertIn(":focus-visible", css)
        self.assertIn("overscroll-behavior: contain", css)
        self.assertNotIn("outline: none", css)
        self.assertNotIn("outline: 0", css)

    def test_antislop_zero_em_dash_and_zero_decorative_emoji(self) -> None:
        for fname in ("index.html", "app.css", "app.js"):
            txt = (UI_DIR / fname).read_text(encoding="utf-8")
            self.assertNotIn("\u2014", txt, f"Em dash forbidden by anti-slop R-02 found in {fname}")
            # Ensure no decorative emoji codepoints in UI
            self.assertIsNone(
                re.search(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", txt),
                f"Decorative emoji found in {fname}",
            )

    def test_wcag_aa_contrast_both_light_and_dark_themes(self) -> None:
        html = (UI_DIR / "index.html").read_text(encoding="utf-8")
        css = (UI_DIR / "app.css").read_text(encoding="utf-8")
        js = (UI_DIR / "app.js").read_text(encoding="utf-8")

        # 1B Eva Tactical Telemetry theme is default on load with standard light toggle preserved
        self.assertIn('data-theme="eva"', html)
        self.assertIn('[data-theme="eva"]', css)
        self.assertIn("tabular-nums", css)
        self.assertIn("prefers-reduced-motion", css)
        self.assertIn('|| "eva"', js)
        for label in ("SYS-01 // HERMES", "SYS-02 // PI-DURABLE", "SYS-03 // AGY", "MEM // HONCHO+GBRAIN"):
            self.assertIn(label, html)
        for token in ("#07080A", "#0D1014", "#FF9E1B", "#2EE59D", "#FF4D5E"):
            self.assertIn(token, css)

        eva_pairs = [
            ("#07080A", "#F4F6F9"),
            ("#0D1014", "#F4F6F9"),
            ("#0D1014", "#A8B3C2"),
            ("#0D1014", "#FF9E1B"),
            ("#0D1014", "#FFB347"),
            ("#FF9E1B", "#07080A"),
            ("#0D1014", "#2EE59D"),
            ("#08291C", "#2EE59D"),
            ("#2B1B05", "#FFB347"),
            ("#2A0C10", "#FF7A85"),
        ]
        light_pairs = [
            ("#F7F6F2", "#1A1917"),
            ("#FFFFFF", "#1A1917"),
            ("#F7F6F2", "#524E46"),
            ("#FFFFFF", "#9A3412"),
            ("#9A3412", "#FFFFFF"),
            ("#FEF3C7", "#78350F"),
            ("#FEE2E2", "#991B1B"),
            ("#DCFCE7", "#166534"),
        ]
        dark_pairs = [
            ("#111315", "#F3F2EE"),
            ("#1A1D21", "#F3F2EE"),
            ("#1A1D21", "#B8B5AD"),
            ("#1A1D21", "#F59E0B"),
            ("#F59E0B", "#111315"),
            ("#3B1D1D", "#FCA5A5"),
            ("#143022", "#86EFAC"),
            ("#332510", "#FCD34D"),
        ]
        for bg, fg in eva_pairs:
            ratio = _contrast_ratio(bg, fg)
            self.assertGreaterEqual(ratio, 6.49, f"Eva WCAG contrast < 6.49:1 for {fg} on {bg}: {ratio:.2f}:1")
        for bg, fg in light_pairs + dark_pairs:
            ratio = _contrast_ratio(bg, fg)
            self.assertGreaterEqual(ratio, 4.5, f"WCAG AA FAIL for {fg} on {bg}: {ratio:.2f}:1")

    def test_ws_authentik_and_direct_cli_bypass_paths(self) -> None:
        nfp_svcs_nix = (REPO_ROOT / "layers/20-services/21-networking/nfp-services.nix").read_text(encoding="utf-8")
        oversight_nix = (REPO_ROOT / "layers/70-agents/77-dash-desk-ui/agent-oversight.nix").read_text(encoding="utf-8")
        appr_nix = (REPO_ROOT / "layers/70-agents/77-dash-desk-ui/approval-ui.nix").read_text(encoding="utf-8")
        catalog_nix = (REPO_ROOT / "layers/70-agents/75-mcp/server-catalog.nix").read_text(encoding="utf-8")
        glados_py = (REPO_ROOT / "layers/70-agents/75-mcp/glados-alert.py").read_text(encoding="utf-8")

        # Browser/PWA route https://gate.nfp.nix & wss://gate.nfp.nix/ws go through Caddy Authentik forward_auth
        self.assertIn("forward_auth localhost:", nfp_svcs_nix)
        self.assertIn("copy_headers X-Authentik-Username", nfp_svcs_nix)
        self.assertIn("handle /outpost.goauthentik.io/*", nfp_svcs_nix)
        self.assertIn("handle /health", nfp_svcs_nix)
        self.assertIn("urgentAlertChannels", oversight_nix)
        self.assertIn('"matrix"', oversight_nix)
        self.assertIn('"ntfy"', oversight_nix)
        self.assertIn("URGENT_ALERT_CHANNELS_JSON", oversight_nix)

        # Local/tailnet CLI & alert clients hit :3102 directly (zero Authentik HTML redirects)
        self.assertIn("127.0.0.1:${toString commandCenterPort}", appr_nix)
        self.assertIn("127.0.0.1:${toString (config.layers.layer-77.agent-oversight.port or 3102)}", catalog_nix)
        self.assertIn("http://127.0.0.1:3102", glados_py)

    def test_zero_deletions_retargeting_and_redundant_uis_disabled(self) -> None:
        # Zero file deletions: superseded modules still exist on disk
        for kept in (
            "layers/70-agents/77-dash-desk-ui/agent_oversight.py",
            "layers/70-agents/77-dash-desk-ui/nfp-gate.nix",
            "layers/70-agents/77-dash-desk-ui/nfp-gate.py",
            "layers/70-agents/71-harness/hermes/dashboard.nix",
            "layers/70-agents/77-dash-desk-ui/jarvis-contracts.nix",
            "layers/40-desktop/48-rofi/todo-system.nix",
        ):
            self.assertTrue((REPO_ROOT / kept).is_file(), f"Zero-deletion invariant violated: missing {kept}")

        # Unified Command Center owns :3102 + gate.nfp.nix behind Authentik SSO
        oversight_nix = (REPO_ROOT / "layers/70-agents/77-dash-desk-ui/agent-oversight.nix").read_text(encoding="utf-8")
        nfp_svcs_nix = (REPO_ROOT / "layers/20-services/21-networking/nfp-services.nix").read_text(encoding="utf-8")
        self.assertIn('tailnetName = "gate";', oversight_nix)
        self.assertIn("sso.enable = true;", oversight_nix)
        self.assertIn("command_center.py", oversight_nix)
        self.assertIn("forward_auth", nfp_svcs_nix)

        # approval-ui retargeted to :3102 (no default legacy directory polling)
        appr_nix = (REPO_ROOT / "layers/70-agents/77-dash-desk-ui/approval-ui.nix").read_text(encoding="utf-8")
        appr_py = (REPO_ROOT / "layers/70-agents/77-dash-desk-ui/approval-ui.py").read_text(encoding="utf-8")
        self.assertIn("COMMAND_CENTER_URL", appr_nix)
        self.assertIn("3102", appr_py)
        self.assertIn("--legacy-poll", appr_py)

        # Redundant UIs disabled cleanly via enable = false
        luffy = (REPO_ROOT / "machines/luffy/default.nix").read_text(encoding="utf-8")
        sanji = (REPO_ROOT / "machines/sanji/default.nix").read_text(encoding="utf-8")
        ai_agent = (REPO_ROOT / "layers/90-profiles/tags/ai-agent.nix").read_text(encoding="utf-8")
        todo_nix = (REPO_ROOT / "layers/70-agents/79-skills/todo-system.nix").read_text(encoding="utf-8")
        self.assertIn("layers.layer-77.nfp-gate.enable = false;", luffy)
        self.assertIn("layers.layer-76.hermes-dashboard.enable = false;", luffy)
        self.assertIn("layers.layer-77.dash-desk-ui.jarvis-pwa.enable = false;", sanji)
        self.assertIn("layers.layer-76.hermes-dashboard.enable = false;", sanji)
        self.assertIn("hermes-dashboard.enable = lib.mkDefault false;", ai_agent)
        self.assertIn("enableWebUi", todo_nix)


if __name__ == "__main__":
    unittest.main()
