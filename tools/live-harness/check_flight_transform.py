"""骑帚飞行 · 带 transform 父级下（贴近 DSH 覆盖层）的复检。

DSH 的 shell.overlay 父级带 transform，`position:fixed` 的包含块会从视口换成那个盒子。
飞行只动 `.srs-stage` 的 transform，理论不受影响 —— 但这一条必须真跑一遍才算数。

    python tools/live-harness/check_flight_transform.py
"""
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import serve  # noqa: E402

from playwright.sync_api import sync_playwright  # noqa: E402

PORT = 8931
fails = []


def ok(name, cond, extra=""):
    if cond:
        print("✓ " + name)
    else:
        fails.append(name)
        print("✗ " + name + (("  " + str(extra)) if extra else ""))


def main():
    httpd = serve.HarnessServer(("127.0.0.1", PORT), serve.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1366, "height": 800})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append("console:" + m.text) if m.type == "error" else None)
        page.goto("http://127.0.0.1:%d/index-transform.html" % PORT)
        page.wait_for_selector(".srs-root", timeout=8000)
        time.sleep(0.9)
        ok("挂件在带 transform 的容器里落位",
           page.evaluate("!!document.querySelector('.stage-wrap .srs-root')"))
        root = page.locator(".srs-root").bounding_box()
        ok("root 在视口内（没被包含块顶飞）",
           root and root["x"] >= -1 and root["y"] >= -1
           and root["x"] + root["width"] <= 1367 and root["y"] + root["height"] <= 801,
           root)

        box = page.locator(".srs-hit").first.bounding_box()
        cx, cy = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        for _ in range(3):
            page.mouse.click(cx, cy)
            time.sleep(0.13)
        time.sleep(0.45)
        fly = page.evaluate("!!document.querySelector('.srs-root.srs-flying')")
        ok("能起飞", fly)
        ok("姿态是 fly", page.evaluate(
            "(() => { const e = document.querySelector('.srs-sprite.is-on');"
            " return e && e.dataset ? e.dataset.pose : ''; })()") == "fly")

        bad = []
        moved = set()
        t0 = time.time()
        while time.time() - t0 < 1.5:
            b = page.evaluate("""(() => {
              const r = document.querySelector('.srs-stage').getBoundingClientRect();
              return {l: r.left, t: r.top, r: r.right, b: r.bottom};
            })()""")
            if b["l"] < -1 or b["t"] < -1 or b["r"] > 1367 or b["b"] > 801:
                bad.append(b)
            moved.add(page.evaluate("document.querySelector('.srs-stage').style.transform"))
            time.sleep(0.07)
        ok("飞行中不出屏", not bad, bad[:3])
        ok("确实在动", len(moved) >= 8, len(moved))

        t0 = time.time()
        while time.time() - t0 < 9 and page.evaluate("!!document.querySelector('.srs-root.srs-flying')"):
            time.sleep(0.05)
        time.sleep(0.3)
        ok("自动落地", not page.evaluate("!!document.querySelector('.srs-root.srs-flying')"))
        ok("落地后 transform 清空",
           page.evaluate("document.querySelector('.srs-stage').style.transform || ''") == "",
           page.evaluate("document.querySelector('.srs-stage').style.transform || ''"))
        ok("全程无 JS 报错", not errors, errors[:4])
        browser.close()
    httpd.shutdown()
    print("")
    if fails:
        print("❌ %d 项未过" % len(fails))
        raise SystemExit(1)
    print("✅ 带 transform 父级下的飞行全绿")


if __name__ == "__main__":
    main()
