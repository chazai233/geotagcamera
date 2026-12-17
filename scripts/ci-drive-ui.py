#!/usr/bin/env python3
"""Drive the app through its transitions on a headless emulator, saving screenshots.

Text-driven (uiautomator dump) so it does not depend on fixed pixel coordinates.
"""
import os
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

PKG = "com.geotagcamera.geotagginglocationonphoto.cn"
LAUNCHER = os.environ.get("ACT_LAUNCHER", PKG + "/.MainActivity")
OUT = sys.argv[1] if len(sys.argv) > 1 else "ci-artifacts"
os.makedirs(OUT, exist_ok=True)


def sh(cmd, timeout=120):
    return subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)


def dump():
    sh("adb shell uiautomator dump /sdcard/ui.xml")
    return sh("adb exec-out cat /sdcard/ui.xml").stdout


def nodes(xml_text):
    out = []
    if "<?xml" not in xml_text:
        return out
    try:
        root = ET.fromstring(xml_text[xml_text.index("<?xml"):])
    except Exception:
        return out
    for n in root.iter("node"):
        label = (n.get("text") or "").strip() or (n.get("content-desc") or "").strip()
        bounds = n.get("bounds") or ""
        if not label or "][" not in bounds:
            continue
        try:
            x1, y1, x2, y2 = map(int, bounds.replace("][", ",").strip("[]").split(","))
        except ValueError:
            continue
        out.append({"label": label, "x": (x1 + x2) // 2, "y": (y1 + y2) // 2})
    return out


def tap_label(xml_text, wanted):
    for w in wanted:
        for n in nodes(xml_text):
            if w in n["label"]:
                sh(f"adb shell input tap {n['x']} {n['y']}")
                print(f"tap [{w}] -> {n['label']} @ {n['x']},{n['y']}", flush=True)
                return True
    return False


def shot(name):
    data = subprocess.run("adb exec-out screencap -p", shell=True, capture_output=True).stdout
    path = os.path.join(OUT, name + ".png")
    with open(path, "wb") as f:
        f.write(data)
    print(f"shot {path} ({len(data)} bytes)", flush=True)


def focus():
    out = sh("adb shell dumpsys window 2>/dev/null | grep -i mCurrentFocus | head -2").stdout.strip()
    print("focus: " + out.replace("\n", " | "), flush=True)
    return out


PRIMER = ["继续", "允许", "While using the app", "Allow", "OK", "确定", "开始", "跳过", "下一步", "完成", "知道了"]


def settle(rounds=12):
    for _ in range(rounds):
        if not tap_label(dump(), PRIMER):
            print("settle: nothing to dismiss", flush=True)
            return
        time.sleep(2.0)


def back():
    sh("adb shell input keyevent 4")


def main():
    focus()
    settle()
    time.sleep(1.0)
    shot("02-after-onboarding")

    for label in ["相册", "加水印", "设置", "拍照", "相册", "设置"]:
        ok = tap_label(dump(), [label])
        if not ok:
            print(f"tab {label} not found", flush=True)
            focus()
            shot("03-missing-" + label)
        time.sleep(1.8)

    for i, entry in enumerate(["关于与法律信息", "离线地图"]):
        tap_label(dump(), ["设置"])
        time.sleep(1.2)
        ok = tap_label(dump(), [entry])
        if not ok:
            print(f"entry {entry} not found", flush=True)
            shot(f"04-missing-{i}")
            continue
        time.sleep(2.0)
        shot(f"05-sub-{i}")
        back()
        time.sleep(2.0)

    tap_label(dump(), ["拍照"])
    time.sleep(1.0)
    sh(f"adb shell am force-stop {PKG}")
    time.sleep(1.5)
    sh(f"adb shell am start -W -n {LAUNCHER}")
    time.sleep(5.0)
    shot("06-coldstart-main")
    focus()


if __name__ == "__main__":
    main()
