#!/bin/sh
# Installs the PakComply agent on macOS (BUILD_SPEC 8.9): shows the privacy
# statement, copies the binary, enrols with a code from your IT admin and
# creates a launchd job that reports every 6 hours. Run with sudo next to
# pakcomply-agent and agent_privacy.md.
#   sudo ./install_macos.sh --server https://pakcomply.example.pk --code ABCD-EFGH-JKLM
#   sudo ./install_macos.sh --uninstall
set -eu
LABEL=pk.pakcomply.agent
BIN=/usr/local/bin/pakcomply-agent
DATA="/Library/Application Support/PakComply"
PLIST=/Library/LaunchDaemons/$LABEL.plist
[ "$(id -u)" -eq 0 ] || { echo "Run with sudo." >&2; exit 1; }

if [ "${1:-}" = "--uninstall" ]; then
  launchctl bootout system "$PLIST" 2>/dev/null || true
  rm -f "$PLIST" "$BIN"; rm -rf "$DATA"; echo "PakComply agent removed."; exit 0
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
cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array><string>$BIN</string><string>report</string></array>
  <key>EnvironmentVariables</key><dict><key>PAKCOMPLY_AGENT_CONFIG</key><string>$DATA/agent.json</string></dict>
  <key>StartInterval</key><integer>21600</integer>
  <key>RunAtLoad</key><true/>
</dict></plist>
PL
chmod 644 "$PLIST"
launchctl bootstrap system "$PLIST"
echo "Installed. Reports every 6 hours."
