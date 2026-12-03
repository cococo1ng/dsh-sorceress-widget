"""骑帚飞行（0.60.0）专项实跑检查。

用真 plugin/client.js + 真 Chromium，验这几条：
  ① 骑帚立绘在 DOM 里，且姿态表里有 fly
  ② 连点人物 3 下 → 起飞：root 带 srs-flying、当前姿态切成 fly、stage 有 transform
  ③ 飞行期间姿态恒为 fly（闲置/打盹/抽牌的 setPose 一律被守卫拦下）
  ④ 每帧真实矩形都在视口内（扫把比立绘宽，不回夹会出屏）
  ⑤ 曲线在动：采样到的 translate 至少出现 8 个不同值
  ⑥ 6 秒后落地：srs-flying 摘掉、transform 清空、姿态回到站姿、__srsFlightLog 有 takeoff/land
  ⑦ 飞行中点一下：立刻落地（不进入拖动）
  ⑧ 配置页「骑帚飞一圈」按钮能直接起飞
  ⑨ 全程无 JS 报错

    python tools/live-harness/check_flight.py
"""
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import serve  # noqa: E402

from playwright.sync_api import sync_playwright  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SHOT_DIR = r"E:\UserData\dsh-workspace\_tools\sorceress-widget\_verify"
PORT = 8903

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


def pose_of(page):
    return page.evaluate(
        "(() => { const e = document.querySelector('.srs-sprite.is-on');"
        " return e && e.dataset ? (e.dataset.pose || '') : ''; })()")


def flying(page):
    return page.evaluate("!!document.querySelector('.srs-root.srs-flying')")


def stage_transform(page):
    return page.evaluate("(document.querySelector('.srs-stage')||{}).style ? document.querySelector('.srs-stage').style.transform : ''")


def tap(page, times=1, gap=0.12):
    box = page.locator(".srs-hit").first.bounding_box()
    cx = box["x"] + box["width"] / 2
    cy = box["y"] + box["height"] / 2
    for _ in range(times):
        page.mouse.click(cx, cy)
        time.sleep(gap)


def wait_land(page, timeout=9.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if not flying(page):
            return True
        time.sleep(0.05)
    return False


def main():
    httpd = start_server()
    url = "http://127.0.0.1:%d/index.html" % PORT
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append("console:" + m.text) if m.type == "error" else None)
        page.goto(url)
        page.wait_for_selector(".srs-root", timeout=8000)
        time.sleep(0.8)

        # ① 立绘与姿态表
        ok("骑帚立绘在 DOM", page.evaluate("!!document.querySelector('.srs-sprite[data-pose=\"fly\"]')"))
        ok("POSES 里有 fly", page.evaluate("(window.__srsAllPoses||[]).includes('fly')"), page.evaluate("window.__srsAllPoses"))
        ar = page.evaluate("""(() => {
          const i = document.querySelector('.srs-sprite[data-pose="fly"]');
          const r = i.getBoundingClientRect();
          return +(r.width / r.height).toFixed(3);
        })()""")
        ok("骑帚图是横向的（宽高比 > 0.75）", ar > 0.75, ar)

        # ② 连点 3 下起飞
        before = pose_of(page)
        tap(page, 3, 0.14)
        time.sleep(0.35)
        ok("连点 3 下后进入飞行", flying(page), "pose=" + pose_of(page))
        ok("起飞后姿态是 fly", pose_of(page) == "fly", "before=" + before + " now=" + pose_of(page))
        tr = stage_transform(page)
        ok("stage 有 transform（translate+rotate+scaleX）",
           tr.startswith("translate(") and "rotate(" in tr and "scaleX(" in tr, tr)
        ok("root 带 srs-flying class", page.evaluate(
            "document.querySelector('.srs-root').classList.contains('srs-flying')"))

        # ③④⑤ 飞 1.5 秒采样：姿态恒 fly / 矩形不出屏 / 位移在变 / 朝向跟着运动方向
        samples = []
        poses = set()
        oob = []
        facing_bad = []
        prev = None
        W, H = 1440, 900
        t0 = time.time()
        while time.time() - t0 < 1.5:
            poses.add(pose_of(page))
            tr = stage_transform(page)
            if tr:
                samples.append(tr)
            mv = page.evaluate("""(() => {
              const s = document.querySelector('.srs-stage').style.transform || '';
              const mt = /translate\\(([-\\d.]+)px,\\s*([-\\d.]+)px\\)/.exec(s);
              const ms = /scaleX\\(([-\\d.]+)\\)/.exec(s);
              return { x: mt ? +mt[1] : 0, sc: ms ? +ms[1] : 1 };
            })()""")
            if prev is not None:
                ddx = mv["x"] - prev["x"]
                # 立绘原图面朝「左」（扫帚穗拖在右后、柄尖朝左上），挂件在右下（未镜像）：
                # 往右飞要翻一次 → scaleX=-1；往左飞保持原样 → scaleX=+1
                if ddx > 3 and mv["sc"] > 0:
                    facing_bad.append({"ddx": ddx, "sc": mv["sc"]})
                if ddx < -3 and mv["sc"] < 0:
                    facing_bad.append({"ddx": ddx, "sc": mv["sc"]})
            prev = mv
            box = page.evaluate("""(() => {
              const r = document.querySelector('.srs-stage').getBoundingClientRect();
              return {l: r.left, t: r.top, r: r.right, b: r.bottom};
            })()""")
            if box["l"] < -1 or box["t"] < -1 or box["r"] > W + 1 or box["b"] > H + 1:
                oob.append(box)
            time.sleep(0.06)
        ok("飞行期间姿态恒为 fly", poses == {"fly"}, poses)
        ok("每帧包围盒都没出屏", not oob, oob[:3])
        ok("位移在变（≥8 个不同 transform）", len(set(samples)) >= 8, len(set(samples)))
        ok("朝向跟着运动方向（不背朝前飞）", not facing_bad, facing_bad[:3])

        # ⑥ 等落地
        shot_mid = os.path.join(SHOT_DIR, "flight-mid.png")
        page.screenshot(path=shot_mid)
        landed = wait_land(page, 9.0)
        ok("约 6 秒后自动落地", landed)
        time.sleep(0.3)
        ok("落地后 srs-flying 摘掉", not flying(page))
        ok("落地后 transform 清空", stage_transform(page) == "", stage_transform(page))
        ok("落地后姿态不是 fly（非固定模式）", pose_of(page) != "fly", pose_of(page))
        ok("落地后姿态是站姿池里的一张",
           pose_of(page) in page.evaluate("window.__srsStandPoses || []"), pose_of(page))
        # 落地那一刻会接一句「骑帚」台词（飞行期间气泡是隐藏的）
        time.sleep(0.3)
        bubble = page.evaluate("""(() => {
          const b = document.querySelector('.srs-bubble');
          return b && b.classList.contains('is-on') ? b.innerText.trim() : '';
        })()""")
        fly_lines = ['上去一圈，很快回来。', '抓稳了，别看下面。', '风大，帽子压好。',
                     '从上面看，这些事都没那么大。', '绕一圈就落地，等我。', '扫把认得路，我认得你。']
        ok("落地后气泡说的是「骑帚」那句", bool(bubble) and bubble in fly_lines, {"bubble": bubble})
        client_js = open(os.path.join(os.path.dirname(HERE), "..", "plugin", "client.js"), encoding="utf-8").read()
        ok("6 句骑帚台词都内联进 client.js", all(x in client_js for x in fly_lines),
           [x for x in fly_lines if x not in client_js])
        sfx = page.evaluate("window.__srsSfx || []")
        ok("落地音走新加的 land（不再借用翻书页 collect）",
           any(str(x).startswith("land:") for x in sfx) and not any(str(x).startswith("collect:") for x in sfx),
           sfx[:6])
        ok("起飞音走新加的 takeoff（不再借用结果铃 bell）",
           any(str(x).startswith("takeoff:") for x in sfx) and not any(str(x).startswith("bell:") for x in sfx),
           sfx[:6])
        log = page.evaluate("window.__srsFlightLog || []")
        ok("__srsFlightLog 记录 takeoff", "takeoff" in log, log)
        ok("__srsFlightLog 记录 land", any(str(x).startswith("land:") for x in log), log)

        # ⑦ 飞行中点一下 = 立刻落地
        tap(page, 3, 0.14)
        time.sleep(0.4)
        ok("再次起飞", flying(page))
        time.sleep(0.6)
        tap(page, 1)
        time.sleep(0.35)
        ok("飞行中点人物 = 提前落地", not flying(page), "pose=" + pose_of(page))

        # ⑧ 配置页按钮
        page.locator(".srs-gear").first.click(force=True)
        page.wait_for_selector(".srs-panel", timeout=4000)
        time.sleep(0.4)
        page.evaluate("""(() => {
          const btn = document.querySelector('[data-act="tab-sound"]');
          if (btn) btn.dispatchEvent(new MouseEvent('click', {bubbles: true}));
        })()""")
        time.sleep(0.4)
        has_btn = page.evaluate("!!document.querySelector('[data-act=\"fly-once\"]')")
        ok("配置页有「骑帚飞一圈」按钮", has_btn)
        if has_btn:
            page.evaluate("""(() => {
              const b = document.querySelector('[data-act="fly-once"]');
              b.dispatchEvent(new MouseEvent('click', {bubbles: true}));
            })()""")
            time.sleep(0.4)
            ok("按钮能直接起飞", flying(page), "pose=" + pose_of(page))
            ok("起飞时面板自动收起", page.evaluate(
                "(() => { const p = document.querySelector('.srs-panel');"
                " return !p || !p.classList.contains('is-on'); })()"))
            wait_land(page, 9.0)

        # ⑨ 截图 + 报错
        page.screenshot(path=os.path.join(SHOT_DIR, "flight-after.png"))
        ok("全程无 JS 报错", not errors, errors[:4])
        browser.close()
    httpd.shutdown()

    print("")
    if fails:
        print("❌ %d 项未过" % len(fails))
        for f in fails:
            print("   - " + f)
        raise SystemExit(1)
    print("✅ 骑帚飞行检查全绿")


if __name__ == "__main__":
    main()
