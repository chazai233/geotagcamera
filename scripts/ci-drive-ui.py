#!/usr/bin/env python3
"""Drive the app through its transitions on a headless emulator, saving screenshots.

Text-driven (uiautomator dump) for in-page targets; fixed bottom-nav coordinates
for the 4 tabs so a tab never gets confused with a page title of the same name.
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

TABS = {"拍照": 135, "加水印": 405, "相册": 675, "设置": 945}
TAB_Y = 2274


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


def find_label(xml_text, wanted):
    for w in wanted:
        for n in nodes(xml_text):
            if w in n["label"]:
                return n
    return None


def tap_label(xml_text, wanted):
    n = find_label(xml_text, wanted)
    if not n:
        return False
    sh(f"adb shell input tap {n['x']} {n['y']}")
    print(f"tap [{wanted[0]}] -> {n['label'][:40]} @ {n['x']},{n['y']}", flush=True)
    return True


def tap_tab(name):
    sh(f"adb shell input tap {TABS[name]} {TAB_Y}")
    print(f"tap tab {name} @ {TABS[name]},{TAB_Y}", flush=True)


def shot(name):
    data = subprocess.run("adb exec-out screencap -p", shell=True, capture_output=True).stdout
    path = os.path.join(OUT, name + ".png")
    with open(path, "wb") as f:
        f.write(data)
    print(f"shot {path} ({len(data)} bytes)", flush=True)


def focus():
    out = sh("adb shell dumpsys window 2>/dev/null | grep -i mCurrentFocus | head -2").stdout.strip()
    print("focus: " + out.replace("\n", " | "), flush=True)


PRIMER = ["继续", "允许", "While using the app", "Allow", "OK", "确定", "开始", "跳过", "下一步", "完成", "知道了"]


def settle(rounds=12):
    for _ in range(rounds):
        if not tap_label(dump(), PRIMER):
            print("settle: nothing to dismiss", flush=True)
            return
        time.sleep(2.0)


def back():
    sh("adb shell input keyevent 4")


def scroll_to(wanted, max_swipes=8):
    """Scroll the current page down until one of the labels shows up."""
    for i in range(max_swipes):
        n = find_label(dump(), wanted)
        if n:
            return n
        sh("adb shell input swipe 540 1900 540 700 300")
        time.sleep(0.8)
    return None


def main():
    focus()

    settle()
    time.sleep(1.0)
    shot("02-camera")

    # 相机页不显示底栏：从右上角齿轮进入「设置」，之后底栏才出现。
    sh("adb shell input tap 1008 220")
    print("tap gear (settings) @ 1008,220", flush=True)
    time.sleep(2.2)
    shot("03-settings")

    # 标签之间交叉淡入。
    for label in ["相册", "加水印", "设置", "相册", "设置"]:
        tap_tab(label)
        time.sleep(2.2)

    # 设置页 -> 子页面（共享轴横向推入）再返回。
    for i, entry in enumerate(["关于与法律信息", "离线地图"]):
        n = scroll_to([entry])
        if not n:
            print(f"entry {entry} not found after scrolling", flush=True)
            shot(f"04-missing-{i}")
            continue
        sh(f"adb shell input tap {n['x']} {n['y']}")
        print(f"open [{entry}] @ {n['x']},{n['y']}", flush=True)
        time.sleep(2.2)
        shot(f"05-sub-{i}")
        back()
        time.sleep(2.2)
        shot(f"05-back-{i}")

    # 回到相机页（底栏在这里存在，可以直接点）。
    tap_tab("拍照")
    time.sleep(2.0)
    shot("05-back-camera")

    # 冷启动：开屏 -> 主界面的淡入。
    sh(f"adb shell am force-stop {PKG}")
    time.sleep(1.0)
    sh(f"adb shell am start -W -n {LAUNCHER}")
    time.sleep(6.0)
    shot("06-coldstart-main")
    focus()


if __name__ == "__main__":
    main()
