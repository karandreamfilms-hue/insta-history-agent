#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
APP="$ROOT/app"
BUILD="$ROOT/build"
DIST="$ROOT/dist"
SDK="${ANDROID_HOME:-/opt/android-sdk}"
BT="$SDK/build-tools/35.0.0"
PLATFORM="$SDK/platforms/android-35/android.jar"

rm -rf "$BUILD"
mkdir -p "$BUILD"/{compiled_res,gen,classes,dex} "$DIST"

echo "[1/6] Compiling Android resources (aapt2)..."
"$BT/aapt2" compile --dir "$APP/res" -o "$BUILD/compiled_res.zip"

echo "[2/6] Linking resources & generating R.java..."
"$BT/aapt2" link \
  -o "$BUILD/unsigned.apk" \
  -I "$PLATFORM" \
  --manifest "$APP/AndroidManifest.xml" \
  -A "$APP/assets" \
  --java "$BUILD/gen" \
  --auto-add-overlay \
  "$BUILD/compiled_res.zip"

echo "[3/6] Compiling Java source (javac)..."
find "$APP/src" "$BUILD/gen" -name "*.java" > "$BUILD/sources.txt"
javac --release 11 -classpath "$PLATFORM" -d "$BUILD/classes" @"$BUILD/sources.txt"

echo "[4/6] Converting bytecode to DEX (d8)..."
"$BT/d8" --lib "$PLATFORM" --min-api 24 --output "$BUILD/dex" $(find "$BUILD/classes" -name "*.class")

echo "[5/6] Packaging classes.dex & zipaligning..."
(cd "$BUILD/dex" && zip -q "$BUILD/unsigned.apk" classes.dex)
"$BT/zipalign" -f -p 4 "$BUILD/unsigned.apk" "$BUILD/aligned.apk"

echo "[6/6] Signing APK (apksigner)..."
KEYSTORE="$BUILD/ceohq-debug.jks"
keytool -genkeypair -noprompt \
  -keystore "$KEYSTORE" \
  -storepass android \
  -keypass android \
  -alias ceohq \
  -keyalg RSA -keysize 2048 -validity 10000 \
  -dname "CN=ItihasXNews CEO HQ, OU=AI Studio, O=ItihasXNews, L=Mumbai, S=MH, C=IN" >/dev/null 2>&1

OUT_APK="$DIST/ItihasXNews-CEO-HQ-v2.apk"
"$BT/apksigner" sign \
  --ks "$KEYSTORE" \
  --ks-pass pass:android \
  --key-pass pass:android \
  --ks-key-alias ceohq \
  --out "$OUT_APK" \
  "$BUILD/aligned.apk"

"$BT/apksigner" verify --verbose "$OUT_APK" | head -n 6
ls -lh "$OUT_APK"
echo "APK_BUILD_SUCCESS: $OUT_APK"
