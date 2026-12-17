#!/usr/bin/env bash
set -x

PKG=com.geotagcamera.geotagginglocationonphoto.cn
OUT=ci-artifacts
mkdir -p "$OUT"

APK=$(ls app/build/outputs/apk/foss/debug/app-foss-x86_64-debug.apk 2>/dev/null || ls app/build/outputs/apk/foss/debug/*universal*.apk)
echo "APK=$APK"

adb wait-for-device
adb shell settings put global window_animation_scale 1.0
adb shell settings put global transition_animation_scale 1.0
adb shell settings put global animator_duration_scale 1.0

adb install -r -g "$APK" || true
adb shell pm grant $PKG android.permission.CAMERA || true
adb shell pm grant $PKG android.permission.ACCESS_FINE_LOCATION || true
adb shell pm grant $PKG android.permission.ACCESS_COARSE_LOCATION || true
adb shell pm grant $PKG android.permission.READ_MEDIA_IMAGES || true

adb shell am start -W -n $PKG/.MainActivity || true
sleep 5

adb shell screenrecord --bit-rate 8000000 --time-limit 150 /sdcard/motion.mp4 &
sleep 1

python3 scripts/ci-drive-ui.py "$OUT" || true

sleep 1
adb shell pkill -INT screenrecord || true
sleep 3
adb pull /sdcard/motion.mp4 "$OUT/motion.mp4" || true
ls -lh "$OUT"
