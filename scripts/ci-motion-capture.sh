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
# 5x slow-motion for the recording: Compose reads animator_duration_scale, so the
# 220ms crossfade becomes 1.1s and survives the software renderer's frame rate.
adb shell settings put global animator_duration_scale 5.0

adb install -r -g "$APK" || true
adb shell pm grant $PKG android.permission.CAMERA || true
adb shell pm grant $PKG android.permission.ACCESS_FINE_LOCATION || true
adb shell pm grant $PKG android.permission.ACCESS_COARSE_LOCATION || true

LAUNCHER=$(adb shell cmd package resolve-activity --brief -c android.intent.category.LAUNCHER "$PKG" | tail -1 | tr -d '\r')
echo "LAUNCHER=$LAUNCHER"
export ACT_LAUNCHER="$LAUNCHER"

# 刚启动完的系统桌面偶尔会 ANR：先回到桌面并关掉系统弹窗，再拉起应用；没到前台就重试。
adb shell input keyevent KEYCODE_HOME || true
adb shell am broadcast -a android.intent.action.CLOSE_SYSTEM_DIALOGS >/dev/null 2>&1 || true
sleep 3
adb shell am start -W -n "$LAUNCHER" || adb shell monkey -p "$PKG" -c android.intent.category.LAUNCHER 1 || true
sleep 6
for try in 1 2 3; do
  if adb shell dumpsys window 2>/dev/null | grep -i mCurrentFocus | grep -q "geotagginglocationonphoto"; then break; fi
  echo "app not in foreground (try $try), retrying launch"
  adb shell am start -W -n "$LAUNCHER" || true
  sleep 6
done
echo "== focus =="
adb shell dumpsys window 2>/dev/null | grep -i "mCurrentFocus\|mFocusedApp" | head -3 || true
adb exec-out screencap -p > "$OUT/01-launched.png" || true

adb shell screenrecord --bit-rate 8000000 --time-limit 150 /sdcard/motion.mp4 &
sleep 1

ACT_LAUNCHER="$LAUNCHER" python3 scripts/ci-drive-ui.py "$OUT" || true

sleep 1
adb shell pkill -INT screenrecord || true
sleep 3
adb pull /sdcard/motion.mp4 "$OUT/motion.mp4" || true
echo "== crash check =="
adb logcat -d -b crash 2>/dev/null | tail -40 || true
ls -lh "$OUT"
