#!/bin/bash
# Tasks.org 4.6.8's APK for the x86_64 emulator, made from the project's GitHub release astrid-4.6.8.apk (run on casablanca):
# the release's only native library is the ARM `lib/armeabi/libaac-encoder.so` (the voice-note encoder), and an x86_64 device
# refuses to install an APK whose libraries are all ARM. The library is replaced by an empty x86_64 shared object of the same
# name: the app loads it where its voice code starts (System.loadLibrary in AACEncoder's static initializer, which the task
# list screen reaches), and a voice note could not be encoded, which nothing in the experiment uses. The APK is signed again
# with the helper's debug key (the project's own signature does not survive any change).
set -euo pipefail
R=/data/users/hyunwoojung/app-builder/tasksorg
SDK=/home/hyunwoojung/Android/Sdk
BT=$SDK/build-tools/35.0.0
T=$(mktemp -d)
cp $R/apks/astrid-4.6.8.apk $T/a.apk
zip -qd $T/a.apk 'lib/*' 'META-INF/*'
mkdir -p $T/lib/x86_64
echo 'int aac_encoder_stub;' > $T/stub.c
gcc -shared -fPIC -o $T/lib/x86_64/libaac-encoder.so $T/stub.c
(cd $T && zip -qr a.apk lib)
$BT/zipalign -f 4 $T/a.apk $T/aligned.apk
$BT/apksigner sign --ks $R/helper/debug.keystore --ks-pass pass:android --key-pass pass:android --out $R/apks/astrid-4.6.8-x86_64.apk $T/aligned.apk
rm -rf $T
ls -la $R/apks/astrid-4.6.8-x86_64.apk
