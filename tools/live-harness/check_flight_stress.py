"""女巫挂件 · 骑帚飞行可靠性压测（动态调试用）。

每条都是「真实交互 → 观察 DOM/状态」，不看代码猜。
    python tools/live-harness/check_flight_stress.py
"""
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import serve  # noqa: E402

from playwright.sync_api import sync_playwright  # noqa: E402

PORT = 8921
fails = []


def ok(name, cond, extra=""):
    if cond:
        print("✓ " + name)
    else:
        fails.append(name)
        print("✗ " + name + (("  " + str(extra)) if extra else ""))


def start_server():
    httpd = serve.HarnessServer(("127.0.0.1", PORT), serve.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


class Page:
    def __init__(self, page):
        self.p = page

    def flying(self):
        return self.p.evaluate("!!document.querySelector('.srs-root.srs-flying')")

    def pose(self):
        return self.p.evaluate(
            "(() => { const e = document.querySelector('.srs-sprite.is-on');"
            " return e && e.dataset ? (e.dataset.pose || '') : ''; })()")

    def transform(self):
        return self.p.evaluate(
            "(document.querySelector('.srs-stage')||{style:{}}).style.transform || ''")

    def stage_box(self):
        return self.p.evaluate("""(() => {
          const r = document.querySelector('.srs-stage').getBoundingClientRect();
          return {l: r.left, t: r.top, r: r.right, b: r.bottom};
        })()""")

    def root_xy(self):
        return self.p.evaluate("""(() => {
          const el = document.querySelector('.srs-root');
          return { l: el.offsetLeft, t: el.offsetTop, w: el.offsetWidth, h: el.offsetHeight };
        })()""")

    def hit_center(self):
        box = self.p.locator(".srs-hit").first.bounding_box()
        return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2

    def tap(self, n=1, gap=0.12):
        cx, cy = self.hit_center()
        for _ in range(n):
            self.p.mouse.click(cx, cy)
            time.sleep(gap)

    def wait_land(self, timeout=9.0):
        t0 = time.time()
        while time.time() - t0 < timeout:
            if not self.flying():
                return True
            time.sleep(0.05)
        return False

    def out_of_view(self):
        b = self.stage_box()
        vp = self.p.viewport_size
        return (b["l"] < -1 or b["t"] < -1 or b["r"] > vp["width"] + 1 or b["b"] > vp["height"] + 1), b


def main():
    httpd = start_server()
    url = "http://127.0.0.1:%d/index.html" % PORT
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1366, "height": 800})
        page.on("pageerror", lambda e: errors.append("pageerror:" + str(e)))
        page.on("console", lambda m: errors.append("console:" + m.text) if m.type == "error" else None)
        page.goto(url)
        page.wait_for_selector(".srs-root", timeout=8000)
        time.sleep(0.8)
        w = Page(page)

        # ── A. 飞行中再连点 3 下：不该叠一架飞机、也不该报错 ──────────
        w.tap(3)
        time.sleep(0.4)
        ok("A1 首次连点起飞", w.flying())
        w.tap(3, 0.1)          # 飞着再连点
        time.sleep(0.5)
        log = page.evaluate("window.__srsFlightLog || []")
        ok("A2 飞行中再连点不会重复起飞（takeoff 只有 1 条）",
           sum(1 for x in log if x == "takeoff") == 1, log[:4])
        # 连点里第一下已经落地，第二、三下重新计数 → 允许一次新起飞，但不能无限叠
        ok("A3 transform 仍是单层（没有 translate 嵌套）", w.transform().count("translate(") <= 1, w.transform())
        w.wait_land(9.0)
        time.sleep(0.3)

        # ── B. 飞行中拖动：应落地、位置不动 ────────────────────────────
        before = w.root_xy()
        w.tap(3)
        time.sleep(0.4)
        ok("B1 起飞", w.flying())
        cx, cy = w.hit_center()
        page.mouse.move(cx, cy)
        page.mouse.down()
        page.mouse.move(cx + 90, cy + 50, steps=6)
        page.mouse.up()
        time.sleep(0.4)
        after = w.root_xy()
        ok("B2 飞行中按下 = 落地", not w.flying())
        ok("B3 那一下没把她拖走", (before["l"], before["t"]) == (after["l"], after["t"]),
           {"before": before, "after": after})

        # ── C. 小窗口（700×480）里飞：不许出屏 ─────────────────────────
        page.set_viewport_size({"width": 700, "height": 480})
        time.sleep(0.5)
        w.tap(3)
        time.sleep(0.4)
        ok("C1 小窗口能起飞", w.flying())
        bad = []
        t0 = time.time()
        while time.time() - t0 < 1.6:
            oob, box = w.out_of_view()
            if oob:
                bad.append(box)
            time.sleep(0.06)
        ok("C2 小窗口飞行不出屏", not bad, bad[:3])
        w.wait_land(9.0)
        time.sleep(0.3)

        # ── D. 缩放 1.6 倍再飞 ────────────────────────────────────────
        page.set_viewport_size({"width": 1366, "height": 800})
        time.sleep(0.4)
        page.evaluate("""(() => {
          const el = document.querySelector('.srs-gear'); if (el) el.click();
        })()""")
        time.sleep(0.5)
        page.evaluate("""(() => {
          const b = document.querySelector('[data-act="tab-sound"]');
          if (b) b.dispatchEvent(new MouseEvent('click', { bubbles: true }));
        })()""")
        time.sleep(0.4)
        page.evaluate("""(() => {
          const b = document.querySelector('[data-act="scale-1.6"]');
          if (b) b.dispatchEvent(new MouseEvent('click', { bubbles: true }));
        })()""")
        time.sleep(0.6)
        scale_ok = page.evaluate("(document.querySelector('.srs-root')||{}).offsetWidth > 240")
        ok("D1 缩放到 1.6 生效", scale_ok, page.evaluate("(document.querySelector('.srs-root')||{}).offsetWidth"))
        page.evaluate("""(() => {
          const b = document.querySelector('[data-act="close"]'); if (b) b.click();
        })()""")
        time.sleep(0.4)
        w.tap(3)
        time.sleep(0.4)
        ok("D2 放大后能起飞", w.flying())
        bad = []
        t0 = time.time()
        while time.time() - t0 < 1.6:
            oob, box = w.out_of_view()
            if oob:
                bad.append(box)
            time.sleep(0.06)
        ok("D3 放大后飞行不出屏", not bad, bad[:3])
        w.wait_land(9.0)
        time.sleep(0.3)

        # ── E. 只留水晶球时点「飞一圈」：安全空转，不报错 ───────────────
        page.evaluate("""(() => {
          const el = document.querySelector('.srs-gear'); if (el) el.click();
        })()""")
        time.sleep(0.5)
        page.evaluate("""(() => {
          const b = document.querySelector('[data-act="toggle-only-panel"]');
          if (b) b.dispatchEvent(new MouseEvent('click', { bubbles: true }));
        })()""")
        time.sleep(0.5)
        mini = page.evaluate("document.querySelector('.srs-root').classList.contains('srs-orb-only')")
        ok("E1 切到只留水晶球", mini)
        page.evaluate("""(() => {
          const b = document.querySelector('[data-act="tab-sound"]');
          if (b) b.dispatchEvent(new MouseEvent('click', { bubbles: true }));
        })()""")
        time.sleep(0.3)
        page.evaluate("""(() => {
          const b = document.querySelector('[data-act="fly-once"]');
          if (b) b.dispatchEvent(new MouseEvent('click', { bubbles: true }));
        })()""")
        time.sleep(0.8)
        ok("E2 只留水晶球时点飞一圈 = 安静什么都不做", not w.flying(), w.transform())
        page.evaluate("""(() => {
          const b = document.querySelector('[data-act="toggle-only-panel"]');
          if (b) b.dispatchEvent(new MouseEvent('click', { bubbles: true }));
        })()""")
        time.sleep(0.5)
        page.evaluate("""(() => {
          const b = document.querySelector('[data-act="close"]'); if (b) b.click();
        })()""")
        time.sleep(0.4)
        ok("E3 还原成有人物", not page.evaluate(
            "document.querySelector('.srs-root').classList.contains('srs-orb-only')"))

        # ── F. 飞行中改窗口大小：不许卡住、不许留在屏外 ─────────────────
        w.tap(3)
        time.sleep(0.5)
        ok("F1 起飞", w.flying())
        page.set_viewport_size({"width": 1000, "height": 620})
        time.sleep(0.6)
        oob, box = w.out_of_view()
        ok("F2 飞行中缩窗后仍在视口内", not oob, box)
        landed = w.wait_land(9.0)
        ok("F3 缩窗后照样落得下来", landed)
        time.sleep(0.3)
        ok("F4 落地后 transform 清空", w.transform() == "", w.transform())
        page.set_viewport_size({"width": 1366, "height": 800})
        time.sleep(0.4)

        # ── G. 连续 5 次起落：没有残留、没有越叠越多 ──────────────────
        page.evaluate("window.__srsFlightLog = []")
        seq_bad = []
        for i in range(5):
            w.tap(3, 0.1)
            time.sleep(0.35)
            if not w.flying():
                seq_bad.append("第 %d 次没起飞" % (i + 1))
            if not w.wait_land(9.0):
                seq_bad.append("第 %d 次没落地" % (i + 1))
                break
            if w.transform() != "":
                seq_bad.append("第 %d 次落地后 transform 残留：%s" % (i + 1, w.transform()))
            time.sleep(0.25)
        log = page.evaluate("window.__srsFlightLog || []")
        ok("G1 连续 5 次起落都干净", not seq_bad, seq_bad)
        ok("G2 5 次起飞 + 5 次落地（日志各 5 条，无多余堆叠）",
           sum(1 for x in log if x == "takeoff") == 5
           and len([x for x in log if str(x).startswith("land:")]) == 5, log)

        # ── H. 飞行中右键：落地，不弹面板 ─────────────────────────────
        w.tap(3)
        time.sleep(0.4)
        cx, cy = w.hit_center()
        page.mouse.click(cx, cy, button="right")
        time.sleep(0.4)
        ok("H1 飞行中右键 = 落地", not w.flying())
        ok("H2 右键没把面板顶出来", not page.evaluate(
            "!!document.querySelector('.srs-panel.is-on')"))

        # ── I. 双击连发（3 秒内多点 6 下）：不炸 ──────────────────────
        w.tap(6, 0.08)
        time.sleep(0.5)
        mid = w.pose()
        w.wait_land(9.0)
        ok("I1 6 连点后状态机没卡死（姿态是 fly 或某个站姿）",
           mid in ("fly", "idle-a", "rest-hands", "think", "look-aside", "dazed",
                   "hold-cup", "stretch", "reading", "smile", "smirk", "annoyed", "bye"), mid)
        ok("I2 6 连点后能正常落地", not w.flying())

        # ── J. 飞行时长符合设计（≈6s） ───────────────────────────────
        time.sleep(3.2)        # 让连点计数窗口（3 秒）先清空，否则第一下就把计数顶到 3
        page.evaluate("window.__srsFlightLog = []")
        w.tap(3)
        time.sleep(0.5)
        ok("J0 清空计数后能正常起飞", w.flying())
        w.wait_land(9.0)
        log = page.evaluate("window.__srsFlightLog || []")
        dur = None
        for x in log:
            if str(x).startswith("land:"):
                dur = int(str(x).split(":")[1])
        ok("J1 一次飞行 ≈6000ms（4200–7500 之间）", dur is not None and 4200 <= dur <= 7500,
           {"log": log, "dur": dur})

        ok("Z1 全程无 JS 报错", not errors, errors[:5])
        browser.close()
    httpd.shutdown()

    print("")
    if fails:
        print("❌ %d 项未过" % len(fails))
        for f in fails:
            print("   - " + f)
        raise SystemExit(1)
    print("✅ 可靠性压测全绿")


if __name__ == "__main__":
    main()
