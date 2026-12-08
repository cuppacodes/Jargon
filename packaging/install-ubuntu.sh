#!/usr/bin/env bash
# Install Jargon on Ubuntu (GNOME): system libraries, the app, the model,
# a login service, and a Ctrl+Alt+J keyboard shortcut.
set -euo pipefail

repo="$(cd "$(dirname "$0")/.." && pwd)"
shortcut="${JARGON_SHORTCUT:-<Control><Alt>j}"

echo "==> System libraries (PortAudio for the microphone, wl-clipboard for output)"
sudo apt-get install -y libportaudio2 wl-clipboard

if ! command -v uv >/dev/null; then
    echo "==> Installing uv"
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.local/bin:$PATH"
fi

echo "==> Installing jargon"
uv tool install --force --overrides "$repo/packaging/uv-overrides.txt" "$repo"

echo "==> Downloading the speech model"
jargon download

echo "==> Starting jargon at login"
mkdir -p ~/.config/systemd/user
cp "$repo/packaging/jargon.service" ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now jargon.service

echo "==> Adding GNOME shortcut $shortcut"
schema=org.gnome.settings-daemon.plugins.media-keys
path=/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/jargon/
current="$(gsettings get $schema custom-keybindings)"
if [[ "$current" != *"$path"* ]]; then
    updated="$(python3 -c 'import ast,sys; l=ast.literal_eval(sys.argv[1].replace("@as ","")); print(str(l+[sys.argv[2]]))' "$current" "$path")"
    gsettings set $schema custom-keybindings "$updated"
fi
key="$schema.custom-keybinding:$path"
gsettings set "$key" name "Jargon dictation"
gsettings set "$key" command "$HOME/.local/bin/jargon toggle"
gsettings set "$key" binding "$shortcut"

echo "Done. Press Ctrl+Alt+J, speak, press again; the text is on your clipboard."
