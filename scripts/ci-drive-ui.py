#!/usr/bin/env python3
"""Drive the app through its transitions on a headless emulator, saving screenshots.

Resolution-agnostic: bottom-nav tabs and the camera gear are located by their
semantic labels inside the top/bottom bands of the uiautomator dump, so the same
script works on 1080x2400 and on the 720x1280 recording profile.
"""
import os
import re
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


def screen_size():
    m = re.search(r"(\d+)x(\d+)", sh("adb shell wm size").stdout)
    if not m:
        return 1080, 2400
    return int(m.group(1)), int(m.group(2))


W, H = screen_size()
print(f"screen: {W}x{H}", flush=True)


def dump():
    # uiautomator dump 在界面不空闲时会直接不写文件（返回 ERROR: could not get idle state），
    # 之前读到的是上一页的旧 xml，导致滚动后找不到设置页条目。这里删旧文件 + 校验输出 + 重试。
    last = ""
    for _ in range(4):
        sh("adb shell rm -f /sdcard/ui.xml")
        r = sh("adb shell uiautomator dump /sdcard/ui.xml", timeout=90)
        last = (r.stdout + r.stderr).strip()
        if "dumped" in last.lower():
            xml = sh("adb exec-out cat /sdcard/ui.xml").stdout
            if "<?xml" in xml:
                return xml
        time.sleep(1.5)
    print("dump failed: " + last[:160].replace("\\n", " "), flush=True)
    return ""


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


def find_label(xml_text, wanted, y_min=0, y_max=10 ** 9):
    for w in wanted:
        for n in nodes(xml_text):
            if w in n["label"] and y_min <= n["y"] <= y_max:
                return n
    return None


def tap_label(xml_text, wanted):
    n = find_label(xml_text, wanted)
    if not n:
        return False
    sh(f"adb shell input tap {n['x']} {n['y']}")
    print(f"tap [{wanted[0]}] -> {n['label'][:40]} @ {n['x']},{n['y']}", flush=True)
    return True


TABS = ["拍照", "加水印", "相册", "设置"]


def tap_tab(name):
    """Tap a bottom-bar tab: same label inside the bottom band, exact match."""
    xml = dump()
    cands = [n for n in nodes(xml) if n["label"] == name and n["y"] > H * 0.9]
    if cands:
        n = cands[0]
        sh(f"adb shell input tap {n['x']} {n['y']}")
        print(f"tap tab {name} @ {n['x']},{n['y']}", flush=True)
        return True
    # 底栏不可见（相机页）时按四等分兜底
    idx = TABS.index(name)
    x = int(W * (idx + 0.5) / 4)
    sh(f"adb shell input tap {x} {int(H * 0.947)}")
    print(f"tap tab {name} (fallback) @ {x},{int(H * 0.947)}", flush=True)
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


PRIMER = ["继续", "允许", "While using the app", "Allow", "OK", "确定", "开始", "跳过", "下一步", "完成", "知道了", "等待", "Close app", "关闭应用"]


def settle(rounds=12):
    for _ in range(rounds):
        if not tap_label(dump(), PRIMER):
            print("settle: nothing to dismiss", flush=True)
            return
        time.sleep(2.0)


def back():
    sh("adb shell input keyevent 4")


def scroll_to(wanted, max_swipes=14):
    """Scroll the current page down until one of the labels shows up above the bottom bar."""
    for i in range(max_swipes):
        n = find_label(dump(), wanted, y_max=int(H * 0.88))
        if n:
            return n
        sh(f"adb shell input swipe {W // 2} {int(H * 0.78)} {W // 2} {int(H * 0.30)} 300")
        time.sleep(0.8)
    return None


def main():
    focus()

    settle()
    time.sleep(1.0)
    shot("02-camera")

    # 相机页不显示底栏：右上角齿轮（content-desc = 设置，位于屏幕顶部）进入设置页。
    n = find_label(dump(), ["设置"], y_max=int(H * 0.25))
    if n:
        sh(f"adb shell input tap {n['x']} {n['y']}")
        print(f"tap gear @ {n['x']},{n['y']}", flush=True)
    else:
        sh(f"adb shell input tap {int(W * 0.933)} {int(H * 0.092)}")
        print("tap gear (fallback)", flush=True)
    time.sleep(2.8)
    shot("03-settings")

    # 标签之间交叉淡入。（CI 把 animator_duration_scale 设为 5，转场放慢 5 倍便于看清）
    for label in ["相册", "加水印", "设置", "相册", "设置"]:
        tap_tab(label)
        time.sleep(2.8)

    # 设置页 -> 子页面（共享轴横向推入）再返回。
    for i, entry in enumerate(["关于与法律信息", "离线地图"]):
        n = scroll_to([entry])
        if not n:
            print(f"entry {entry} not found after scrolling", flush=True)
            shot(f"04-missing-{i}")
            continue
        sh(f"adb shell input tap {n['x']} {n['y']}")
        print(f"open [{entry}] @ {n['x']},{n['y']}", flush=True)
        time.sleep(3.2)
        shot(f"05-sub-{i}")
        back()
        time.sleep(3.2)
        shot(f"05-back-{i}")

    # 回到相机页。
    tap_tab("拍照")
    time.sleep(2.6)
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
