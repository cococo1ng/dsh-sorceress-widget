// SkillHub（skillhub.cn）更新已有 Skill：读 _publish/publish-target.json，上传 zip → 填版本/变更说明 → 提交审核。
// 用法：ego-browser nodejs -e "await import('file:///E:/UserData/dsh-workspace/_tools/sorceress-widget/scripts/ego/skillhub-skill.mjs')"
const { join } = await import("node:path");
const { readFile } = await import("node:fs/promises");

const HERE = import.meta.dirname;
const ROOT = join(HERE, "..", "..");
const cfg = JSON.parse(await readFile(join(ROOT, "_publish", "publish-target.json"), "utf8"));
console.log("目标 Skill v" + cfg.skillVersion, cfg.skillZip);

const task = await taskSpace("skillhub sorceress");
const page = task.page("p1");

await page.goto("https://skillhub.cn/dashboard", { waitUntil: "domcontentloaded", timeout: 60000 });
await page.waitForTimeout(3500);

const logged = await page.evaluate(() => !(document.body.innerText || "").includes("需要登录"));
if (!logged) {
  console.log("❌ 未登录 skillhub.cn —— 先扫码登录再跑");
  process.exit(2);
}

// 1) 点卡片上的「更新」（是 span onclick，不是 button）
const opened = await page.evaluate((slug) => {
  const norm = (s) => (s || "").replace(/\s+/g, " ").trim();
  const spans = [...document.querySelectorAll("span")].filter((el) => norm(el.innerText) === "更新");
  for (const sp of spans) {
    let el = sp;
    for (let i = 0; i < 5 && el; i++) {
      el = el.parentElement;
      if (!el) break;
      const t = norm(el.innerText);
      if (t.includes("slug:") && t.includes(slug)) { sp.click(); return { ok: true }; }
    }
  }
  return { ok: false, spans: spans.length };
}, "sorceress-widget");
console.log("打开更新弹窗：", JSON.stringify(opened));
if (!opened.ok) { console.log("❌ 没找到 sorceress-widget 卡片的「更新」"); process.exit(1); }

await page.waitForSelector('input[type=file][accept*="zip"]', { state: "attached", timeout: 15000 });

// 2) 上传 zip（包里只有文本，平台会拒收二进制）
await page.setInputFiles('input[type=file][accept*="zip"]', [cfg.skillZip]);

// 3) 等解析结束
let done = false;
for (let i = 0; i < 14; i++) {
  await page.waitForTimeout(2500);
  done = await page.evaluate(() => {
    const t = document.body.innerText;
    return !t.includes("正在上传并检查") && !t.includes("正在准备安装包");
  });
  if (done) break;
}
console.log("解析完成：", done);

// 4) 版本号 + 变更说明
await page.fill('input[placeholder="1.0.0"]', String(cfg.skillVersion));
await page.fill('textarea[placeholder="描述本次版本的主要变更内容"]', cfg.skillNotes);
await page.waitForTimeout(600);

const before = await page.evaluate(() => {
  const ver = document.querySelector('input[placeholder="1.0.0"]');
  const note = document.querySelector('textarea[placeholder="描述本次版本的主要变更内容"]');
  return { version: ver ? ver.value : null, noteLen: note ? note.value.length : 0 };
});
console.log("提交前：", JSON.stringify(before));
if (!before.version || String(before.version) !== String(cfg.skillVersion)) {
  console.log("❌ 版本号没填对，停止");
  process.exit(1);
}

// 5) 提交
const clicked = await page.evaluate(() => {
  const norm = (s) => (s || "").replace(/\s+/g, " ").trim();
  const b = [...document.querySelectorAll("button")].find((x) => norm(x.innerText) === "更新 Skill");
  if (!b) return false;
  b.click();
  return true;
});
console.log("点「更新 Skill」：", clicked);

await page.waitForTimeout(6000);

const after = await page.evaluate(() => {
  const norm = (s) => (s || "").replace(/\s+/g, " ").trim();
  const body = norm(document.body.innerText);
  const m = body.match(/V\s*[\d.]+\s*(安全审核中|已发布)/);
  return {
    submitted: body.includes("已提交") || body.includes("提交成功"),
    versionTag: m ? m[0] : null,
    tail: body.slice(-260),
  };
});
console.log(JSON.stringify(after, null, 2));
