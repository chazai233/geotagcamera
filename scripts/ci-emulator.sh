#!/usr/bin/env bash
# Boot a headless emulator with plain SDK tools (no third-party action) and record.
set -x

SDK="${ANDROID_HOME:-/usr/local/lib/android/sdk}"
OUT=ci-artifacts
mkdir -p "$OUT"

echo "== kvm =="
ls -l /dev/kvm || echo "no /dev/kvm"
sudo chmod 666 /dev/kvm 2>/dev/null || true

echo "== accel check =="
"$SDK/emulator/emulator" -accel-check || true

echo "== install system image =="
yes | "$SDK/cmdline-tools/latest/bin/sdkmanager" --install \
  "platform-tools" "emulator" "system-images;android-34;google_apis;x86_64" > "$OUT/05-sysimage.log" 2>&1 || tail -20 "$OUT/05-sysimage.log"

echo "== create avd =="
echo no | "$SDK/cmdline-tools/latest/bin/avdmanager" create avd -n ci34 \
  -k "system-images;android-34;google_apis;x86_64" -d pixel_6 --force || tail -20 "$OUT/05-sysimage.log"

ACCEL=""
if [ -e /dev/kvm ]; then ACCEL="-accel on"; else ACCEL="-accel off"; fi
echo "accel flags: $ACCEL"

nohup "$SDK/emulator/emulator" -avd ci34 -no-window -no-audio -no-boot-anim -no-snapshot \
  -gpu swiftshader_indirect -camera-back emulated -memory 3072 $ACCEL \
  > "$OUT/emulator.log" 2>&1 &
EMU_PID=$!
echo "emulator pid=$EMU_PID"

adb start-server
adb wait-for-device

echo "== waiting for boot =="
for i in $(seq 1 120); do
  BOOT=$(adb shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')
  if [ "$BOOT" = "1" ]; then echo "booted after ${i}0s"; break; fi
  sleep 10
done
adb shell input keyevent 82 || true
adb shell settings put global window_animation_scale 1.0 || true
adb shell settings put global transition_animation_scale 1.0 || true
adb shell settings put global animator_duration_scale 1.0 || true

bash scripts/ci-motion-capture.sh 2>&1 | tee "$OUT/04-record.log"
echo "record step exit=$?"
