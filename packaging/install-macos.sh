#!/usr/bin/env bash
# Install Jargon on macOS: the app, the model, and an agent that runs `jargon daemon`.
# The agent starts at login only with --start-at-login; run again without it to stop that.
# The hotkey is Ctrl+Option+J. macOS must grant permissions; see the end of this script.
set -euo pipefail

repo="$(cd "$(dirname "$0")/.." && pwd)"
agent=com.jargon.daemon
at_login="$HOME/Library/LaunchAgents/$agent.plist"  # macOS loads these at every login
this_session="$HOME/.local/share/jargon/$agent.plist"  # loaded now, not at the next login
plist="$this_session"
[[ "${1:-}" == "--start-at-login" ]] && plist="$at_login"

if ! command -v uv >/dev/null; then
    echo "==> Installing uv"
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.local/bin:$PATH"
fi

echo "==> Installing jargon"
uv tool install --force "$repo"
bin="$(uv tool dir --bin)/jargon"

echo "==> Downloading the speech model"
"$bin" download

if [[ "$plist" == "$at_login" ]]; then
    echo "==> Starting jargon now and at login"
else
    echo "==> Starting jargon now (not at login: add --start-at-login for that)"
fi
rm -f "$at_login" "$this_session"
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

Done. macOS will ask for:
  - microphone access, the first time you dictate
  - "would like to control this computer" (Accessibility), only if output = "type"
For each one, click Open System Settings and turn on the switch next to the entry
(it may be named python3, jargon or Terminal). Then restart Jargon so they take effect:

    launchctl kickstart -k gui/$(id -u)/$agent

Press Ctrl+Option+J, speak, press again; the text is on your clipboard.
If nothing happens, see ~/.local/share/jargon/jargon.log.
MSG
