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
launchctl bootout "gui/$(id -u)/$agent" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$plist"

python="$("$(uv tool dir)/jargon/bin/python" -c 'import os, sys; print(os.path.realpath(sys.executable))')"
cat <<MSG

Done. One manual step: macOS must allow Jargon to hear you, see the hotkey, and type.
In System Settings > Privacy & Security, add this program (press Cmd+Shift+G in the
file picker and paste the path) under Accessibility and Input Monitoring:

    $python

Microphone access is requested the first time you dictate. Then restart the agent:

    launchctl kickstart -k gui/$(id -u)/$agent

Press Ctrl+Option+J, speak, press again; the text is typed where your cursor is.
MSG
open "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility" || true
