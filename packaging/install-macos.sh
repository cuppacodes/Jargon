#!/usr/bin/env bash
# Install Jargon on macOS: the app, the model, and a login agent.
# The hotkey is Ctrl+Option+J. macOS must grant permissions; see the end of this script.
set -euo pipefail

repo="$(cd "$(dirname "$0")/.." && pwd)"
agent=com.jargon.daemon
plist="$HOME/Library/LaunchAgents/$agent.plist"

if ! command -v uv >/dev/null; then
    echo "==> Installing uv"
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.local/bin:$PATH"
fi

echo "==> Installing jargon"
uv tool install --force --overrides "$repo/packaging/uv-overrides.txt" "$repo"
bin="$(uv tool dir --bin)/jargon"

echo "==> Downloading the speech model"
"$bin" download

echo "==> Starting jargon at login"
mkdir -p "$(dirname "$plist")"
sed "s|JARGON_BIN|$bin|" "$repo/packaging/$agent.plist" > "$plist"
# On a re-install, stop the old agent and wait until macOS has fully unloaded it;
# starting it again too soon fails with "Bootstrap failed: 5: Input/output error".
domain="gui/$(id -u)"
launchctl bootout "$domain/$agent" 2>/dev/null || true
for _ in $(seq 20); do
    launchctl print "$domain/$agent" >/dev/null 2>&1 || break
    sleep 0.5
done
launchctl bootstrap "$domain" "$plist"

cat <<MSG

Done. macOS will now ask for permissions, possibly one pop-up at a time:
  - "would like to control this computer" (Accessibility)
  - "would like to receive keystrokes"    (Input Monitoring)
  - microphone access, the first time you dictate
For each one, click Open System Settings and turn on the switch next to the entry
(it may be named python3, jargon or Terminal). Then restart Jargon so they take effect:

    launchctl kickstart -k gui/$(id -u)/$agent

Press Ctrl+Option+J, speak, press again; the text is typed where your cursor is.
If nothing happens, see ~/.local/share/jargon/jargon.log.
MSG
