#!/usr/bin/env bash
# Build dist/Jargon.dmg: drag Jargon to Applications and open it. Model included, unsigned.
set -euo pipefail
cd "$(dirname "$0")/.."

model="${JARGON_MODEL:-distil-small.en}"
build=build/macos
rm -rf "$build" dist/jargon dist/Jargon.app dist/Jargon.dmg
mkdir -p "$build" dist

echo "==> Fetching the model"
JARGON_MODELS_DIR="$build/models" uv run --frozen jargon download --model "$model"

echo "==> Building Jargon.app"
JARGON_MODEL_DIR="$build/models/$model" \
    uv run --frozen --group build pyinstaller --noconfirm \
        --workpath "$build/work" --distpath dist packaging/app/jargon.spec

echo "==> Making the disk image"
stage="$build/dmg"
mkdir -p "$stage"
cp -R dist/Jargon.app "$stage/"
ln -s /Applications "$stage/Applications"
hdiutil create -volname Jargon -srcfolder "$stage" -ov -format UDZO dist/Jargon.dmg >/dev/null

echo "Built dist/Jargon.dmg"
