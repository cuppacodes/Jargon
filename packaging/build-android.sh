#!/usr/bin/env bash
# Build dist/Jargon.apk, model included.
# Needs Java 21 and the Android SDK:
#   brew install openjdk@21 && brew install --cask android-commandlinetools
#   sdkmanager "platforms;android-36" "build-tools;36.0.0" "platform-tools"
set -euo pipefail
cd "$(dirname "$0")/../android"

if [[ "$(uname)" == Darwin ]]; then
    export JAVA_HOME="${JAVA_HOME:-/opt/homebrew/opt/openjdk@21/libexec/openjdk.jdk/Contents/Home}"
    export ANDROID_HOME="${ANDROID_HOME:-/opt/homebrew/share/android-commandlinetools}"
fi

releases=https://github.com/k2-fsa/sherpa-onnx/releases/download
library=sherpa-onnx-static-link-onnxruntime-2.0.4.aar
library_sha256=0a8a733aeec4da28f0a22375606ee1c7d8b9c7125babd707a9a0d4e3a3975087
model=sherpa-onnx-nemo-parakeet_tdt_transducer_110m-en-36000-int8
model_sha256=f628312e9fdf8686374cb01a69425c41732529d540860311f16f37cbc32cfe9b

fetch() { # url sha256 file
    curl -fsSL -o "$3.part" "$1"
    echo "$2  $3.part" | shasum -a 256 -c - >/dev/null
    mv "$3.part" "$3"
}

if [[ ! -f app/libs/sherpa-onnx.aar ]]; then
    echo "==> Fetching the speech library"
    mkdir -p app/libs
    fetch "$releases/v2.0.4/$library" "$library_sha256" app/libs/sherpa-onnx.aar
fi

if [[ ! -f app/src/main/assets/model/tokens.txt ]]; then
    echo "==> Fetching the model"
    mkdir -p build app/src/main/assets/model app/src/androidTest/assets
    fetch "$releases/asr-models/$model.tar.bz2" "$model_sha256" build/model.tar.bz2
    tar xjf build/model.tar.bz2 -C build
    mv "build/$model/test_wavs/0.wav" app/src/androidTest/assets/speech.wav
    mv "build/$model"/{encoder,decoder,joiner}.int8.onnx "build/$model/tokens.txt" app/src/main/assets/model/
    rm -r "build/$model" build/model.tar.bz2
fi

echo "==> Building the app"
./gradlew --quiet testDebugUnitTest assembleRelease
mkdir -p ../dist
cp app/build/outputs/apk/release/app-release.apk ../dist/Jargon.apk
echo "Built dist/Jargon.apk"
