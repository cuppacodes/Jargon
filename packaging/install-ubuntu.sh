#!/usr/bin/env bash
# Install Jargon on Ubuntu (GNOME): system libraries, the app, the model, a systemd user
# service, and a Ctrl+Alt+J keyboard shortcut. The service starts at login only with
# --start-at-login; run again without it to stop that.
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
uv tool install --force "$repo"

echo "==> Downloading the speech model"
jargon download

mkdir -p ~/.config/systemd/user
cp "$repo/packaging/jargon.service" ~/.config/systemd/user/
systemctl --user daemon-reload
if [[ "${1:-}" == "--start-at-login" ]]; then
    echo "==> Starting jargon now and at login"
    systemctl --user enable jargon.service
else
    echo "==> Starting jargon now (not at login: add --start-at-login for that)"
    systemctl --user disable jargon.service 2>/dev/null || true
fi
systemctl --user restart jargon.service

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
