#!/usr/bin/env bash
# Build dist/Jargon-x86_64.AppImage: one file, double-click to run, model included.
# Needs: uv, libportaudio2, wl-clipboard (sudo apt install libportaudio2 wl-clipboard).
set -euo pipefail
cd "$(dirname "$0")/.."

model="${JARGON_MODEL:-distil-small.en}"
arch="$(uname -m)"
build=build/linux
rm -rf "$build" dist/jargon
mkdir -p "$build" dist

echo "==> Fetching the model"
JARGON_MODELS_DIR="$build/models" uv run --frozen jargon download --model "$model"

echo "==> Freezing the app"
JARGON_MODEL_DIR="$build/models/$model" \
JARGON_PORTAUDIO="$(ldconfig -p | awk '/libportaudio.so.2 /{print $NF; exit}')" \
JARGON_WL_COPY="$(command -v wl-copy)" \
    uv run --frozen --group build pyinstaller --noconfirm \
        --workpath "$build/work" --distpath dist packaging/app/jargon.spec

echo "==> Packing the AppImage"
appdir="$build/Jargon.AppDir"
mkdir -p "$appdir/usr"
cp -r dist/jargon "$appdir/usr/bin"
cp packaging/app/jargon.desktop packaging/app/jargon.svg "$appdir/"
cat > "$appdir/AppRun" <<'RUN'
#!/bin/sh
exec "$(dirname "$(readlink -f "$0")")/usr/bin/jargon" "$@"
RUN
chmod +x "$appdir/AppRun"

tool="$build/appimagetool"
curl -fsSL -o "$tool" \
    "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-$arch.AppImage"
chmod +x "$tool"
ARCH="$arch" APPIMAGE_EXTRACT_AND_RUN=1 "$tool" --no-appstream "$appdir" "dist/Jargon-$arch.AppImage"

echo "Built dist/Jargon-$arch.AppImage"
