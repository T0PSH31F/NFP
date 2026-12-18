#!/data/data/com.termux/files/usr/bin/bash
# Setup NFP Chopper Bridge inside Termux + Termux:Boot + Shizuku on Android.
set -euo pipefail

TOKEN="${1:-}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "[NFP] Installing Termux dependencies..."
pkg update -y
pkg install -y python termux-api openssh tmux

mkdir -p "$HOME/.local/bin" "$HOME/.config/nfp" "$HOME/.local/var/log" "$HOME/.termux/boot"

if [ -f "$SCRIPT_DIR/chopper_bridge.py" ]; then
  cp -f "$SCRIPT_DIR/chopper_bridge.py" "$HOME/.local/bin/chopper_bridge.py"
  chmod 700 "$HOME/.local/bin/chopper_bridge.py"
fi

if [ -z "$TOKEN" ] && [ ! -s "$HOME/.config/nfp/chopper-bridge.token" ]; then
  read -rsp "Paste NFP chopper-bridge API token (from 'chopper-bridge-token' on desktop): " TOKEN
  echo ""
fi
if [ -n "$TOKEN" ]; then
  printf '%s\n' "$TOKEN" >"$HOME/.config/nfp/chopper-bridge.token"
  chmod 600 "$HOME/.config/nfp/chopper-bridge.token"
fi

cat >"$HOME/.termux/boot/start-nfp-bridge.sh" <<'EOF'
#!/data/data/com.termux/files/usr/bin/bash
export PATH="/data/data/com.termux/files/usr/bin:$HOME/.local/bin:$PATH"
termux-wake-lock || true

if ! pgrep -x sshd >/dev/null 2>&1; then
  sshd || true
fi

if ! pgrep -f "chopper_bridge\.py" >/dev/null 2>&1; then
  nohup sh -c '
    while true; do
      python3 "$HOME/.local/bin/chopper_bridge.py" >> "$HOME/.local/var/log/chopper-bridge.log" 2>&1 || true
      sleep 3
    done
  ' >/dev/null 2>&1 &
fi
EOF
chmod 700 "$HOME/.termux/boot/start-nfp-bridge.sh"

# Stop any old ad-hoc server on 8000 and launch the persistent bridge now
pkill -f "http\.server" >/dev/null 2>&1 || true
pkill -f "chopper_bridge\.py" >/dev/null 2>&1 || true
"$HOME/.termux/boot/start-nfp-bridge.sh"

echo ""
echo "[NFP] Termux boot bridge installed and started."
if [ ! -x "$HOME/.local/bin/rish" ]; then
  echo "[ACTION NEEDED FOR UI AUTOMATION]"
  echo "  1. Open Shizuku -> Start via Wireless debugging."
  echo "  2. Tap 'Use Shizuku in terminal apps' -> Export files -> save into $HOME/.local/bin/"
  echo "  3. Run: chmod +x ~/.local/bin/rish && sed -i 's/PKG/com.termux/' ~/.local/bin/rish"
  echo "  4. In Android Settings -> Apps -> Tailscale, Termux, Termux:Boot, Termux:API -> Battery -> Unrestricted."
fi
