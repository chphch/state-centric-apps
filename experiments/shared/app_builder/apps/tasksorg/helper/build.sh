#!/bin/bash
# Builds bridge.apk (no gradle): javac against the SDK's android.jar, d8, aapt2, apksigner with a throwaway debug key.
# Run on casablanca: bash build.sh <out dir>
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
OUT="${1:?out dir}"
SDK="${ANDROID_HOME:-$HOME/Android/Sdk}"
BT="$SDK/build-tools/35.0.0"
JAR="$SDK/platforms/android-29/android.jar"
mkdir -p "$OUT/classes"
javac -source 8 -target 8 -cp "$JAR" -d "$OUT/classes" "$HERE"/src/com/dataact/bridge/*.java 2>&1 | grep -v "^Note\|warning" || true
"$BT/d8" --min-api 21 --lib "$JAR" --output "$OUT" $(find "$OUT/classes" -name '*.class')
"$BT/aapt2" link -o "$OUT/bridge-unsigned.apk" --manifest "$HERE/AndroidManifest.xml" -I "$JAR" --min-sdk-version 21 --target-sdk-version 29
(cd "$OUT" && zip -qj bridge-unsigned.apk classes.dex)
[ -f "$OUT/debug.keystore" ] || keytool -genkeypair -keystore "$OUT/debug.keystore" -storepass android -keypass android -alias k -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=bridge" >/dev/null 2>&1
"$BT/zipalign" -f 4 "$OUT/bridge-unsigned.apk" "$OUT/bridge-aligned.apk"
"$BT/apksigner" sign --ks "$OUT/debug.keystore" --ks-pass pass:android --key-pass pass:android --out "$OUT/bridge.apk" "$OUT/bridge-aligned.apk"
ls -la "$OUT/bridge.apk"
