#!/usr/bin/env bash
# Boot a headless emulator with plain SDK tools (no third-party action) and record.
set -x

SDK="${ANDROID_HOME:-/usr/local/lib/android/sdk}"
OUT=ci-artifacts
mkdir -p "$OUT"
export PATH="$SDK/platform-tools:$SDK/emulator:$SDK/cmdline-tools/latest/bin:$PATH"
export ANDROID_USER_HOME="$HOME/.android"
export ANDROID_AVD_HOME="$HOME/.android/avd"
mkdir -p "$ANDROID_AVD_HOME"

echo "== kvm =="
ls -l /dev/kvm || echo "no /dev/kvm"
sudo chmod 666 /dev/kvm 2>/dev/null || true

echo "== accel check =="
"$SDK/emulator/emulator" -accel-check || true

echo "== install packages =="
(yes | sdkmanager --install "platform-tools" "emulator" "system-images;android-34;google_apis;x86_64") > "$OUT/05-sysimage.log" 2>&1
command -v adb || echo "MISSING adb"
command -v emulator || echo "MISSING emulator"

echo "== create avd (720x1280 to raise the software-rendered frame rate) =="
(echo no | avdmanager create avd -n ci34 -k "system-images;android-34;google_apis;x86_64" -d pixel_6 --force) 2>&1 | tail -3
CFG="$ANDROID_AVD_HOME/ci34.avd/config.ini"
sed -i -E 's/^hw.lcd.width=.*/hw.lcd.width=720/; s/^hw.lcd.height=.*/hw.lcd.height=1280/; s/^hw.lcd.density=.*/hw.lcd.density=320/' "$CFG"
grep -E "hw.lcd" "$CFG" || true
ls -l "$ANDROID_AVD_HOME" || true
"$SDK/emulator/emulator" -list-avds || true

ACCEL="-accel on"
[ -e /dev/kvm ] || ACCEL="-accel off"
echo "accel flags: $ACCEL"

nohup "$SDK/emulator/emulator" -avd ci34 -no-window -no-audio -no-boot-anim -no-snapshot \
  -gpu swiftshader_indirect -camera-back emulated -memory 3072 $ACCEL \
  > "$OUT/emulator.log" 2>&1 &
EMU_PID=$!
echo "emulator pid=$EMU_PID"

adb start-server
timeout 300 adb wait-for-device || { echo "adb wait-for-device timed out"; tail -60 "$OUT/emulator.log"; exit 1; }

echo "== waiting for boot =="
BOOTED=0
for i in $(seq 1 60); do
  BOOT=$(adb shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')
  echo "  poll $i boot=[$BOOT]"
  if [ "$BOOT" = "1" ]; then BOOTED=1; echo "booted after ${i}0s"; break; fi
  if ! kill -0 "$EMU_PID" 2>/dev/null; then echo "emulator died"; tail -60 "$OUT/emulator.log"; exit 1; fi
  sleep 10
done

if [ "$BOOTED" != "1" ]; then
  echo "boot never completed"
  tail -60 "$OUT/emulator.log"
  exit 1
fi

adb shell input keyevent 82 || true
adb shell svc power stayon true || true
adb shell settings put system screen_off_timeout 1800000 || true
adb shell settings put global window_animation_scale 1.0 || true
adb shell settings put global transition_animation_scale 1.0 || true
# 5x slow-motion: Compose reads animator_duration_scale, so 220ms crossfades last 1.1s
# and survive the software renderer low frame rate in the screenrecord.
adb shell settings put global animator_duration_scale 5.0 || true
adb devices

bash scripts/ci-motion-capture.sh 2>&1 | tee "$OUT/04-record.log"
echo "record step exit=$?"
tail -20 "$OUT/emulator.log" || true
