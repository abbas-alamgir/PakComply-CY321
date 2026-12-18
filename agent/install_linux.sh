#!/bin/sh
# Installs the PakComply agent on Linux (BUILD_SPEC 8.9): shows the privacy
# statement, copies the binary, enrols with a code from your IT admin and
# creates a systemd timer that reports every 6 hours. Run as root next to
# pakcomply-agent and agent_privacy.md.
#   sudo ./install_linux.sh --server https://pakcomply.example.pk --code ABCD-EFGH-JKLM
#   sudo ./install_linux.sh --uninstall
set -eu
BIN=/usr/local/bin/pakcomply-agent
DATA=/etc/pakcomply
UNIT=/etc/systemd/system/pakcomply-agent
[ "$(id -u)" -eq 0 ] || { echo "Run as root (sudo)." >&2; exit 1; }

if [ "${1:-}" = "--uninstall" ]; then
  systemctl disable --now pakcomply-agent.timer 2>/dev/null || true
  rm -f "$UNIT.service" "$UNIT.timer" "$BIN"; rm -rf "$DATA"; systemctl daemon-reload
  echo "PakComply agent removed."; exit 0
fi
SERVER=""; CODE=""; OWNER=""
while [ $# -gt 0 ]; do
  case "$1" in
    --server) SERVER="$2"; shift 2;; --code) CODE="$2"; shift 2;; --owner-email) OWNER="$2"; shift 2;;
    *) echo "Unknown option $1" >&2; exit 1;;
  esac
done
[ -n "$SERVER" ] && [ -n "$CODE" ] || { echo "--server and --code are required." >&2; exit 1; }
cat "$(dirname "$0")/agent_privacy.md"
printf 'Install the PakComply agent? [y/N] '; read -r ok; [ "$ok" = "y" ] || exit 1

install -m 755 "$(dirname "$0")/pakcomply-agent" "$BIN"
mkdir -p "$DATA"; chmod 700 "$DATA"
export PAKCOMPLY_AGENT_CONFIG="$DATA/agent.json"
if [ -n "$OWNER" ]; then "$BIN" enroll --server "$SERVER" --code "$CODE" --owner-email "$OWNER"
else "$BIN" enroll --server "$SERVER" --code "$CODE"; fi
cat > "$UNIT.service" <<U
[Unit]
Description=PakComply agent report (read-only)
[Service]
Type=oneshot
Environment=PAKCOMPLY_AGENT_CONFIG=$DATA/agent.json
ExecStart=$BIN report
U
cat > "$UNIT.timer" <<T
[Unit]
Description=PakComply agent every 6 hours
[Timer]
OnBootSec=5min
OnUnitActiveSec=6h
Persistent=true
[Install]
WantedBy=timers.target
T
systemctl daemon-reload
systemctl enable --now pakcomply-agent.timer
echo "Installed. Reports every 6 hours."
