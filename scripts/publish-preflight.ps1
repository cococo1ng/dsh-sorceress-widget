# 发版前置体检：一次把「能不能发」查清楚，别等发到一半才发现缺东西。
#
# 用法：
#   powershell -NoProfile -File scripts\publish-preflight.ps1
#   powershell -NoProfile -File scripts\publish-preflight.ps1 -SkipTests   # 只查结构/凭据，不跑审计
#
# 退出码：0 = 可以发；1 = 有硬伤（红色项）
#
# 来源：2026-12-01 三平台发版复盘。那次踩到的坑全部固化成这里的检查项：
#   · 版本号三处不一致 / CHANGELOG 顶部没这一段        → 审计会拦，但先在这里拦
#   · npm 在仓库根跑 `npm publish plugin`（被当成包名） → 这里给出唯一正确命令
#   · npm 登录 token 发不了包（只认 granular + Bypass 2FA）
#   · skillhub 的 SKILL.md 版本与 publish-target.json 对不上
#   · 明文 token 落在仓库里（_sync/token.txt、临时 .npmrc）

param(
  [switch]$SkipTests,
  [string]$Repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
)

$ErrorActionPreference = 'Stop'
Set-Location $Repo

$fail = 0
$warn = 0
function Ok($m) { Write-Host "  ✓ $m" -ForegroundColor Green }
function Bad($m) { Write-Host "  ✗ $m" -ForegroundColor Red; $script:fail++ }
function Warn($m) { Write-Host "  ! $m" -ForegroundColor Yellow; $script:warn++ }
function Head($m) { Write-Host "`n$m" -ForegroundColor Cyan }

# ── 1. 版本三处一致 + CHANGELOG 顶部 ──
Head "1. 版本一致性"
$rootPkg = Get-Content package.json -Raw -Encoding UTF8 | ConvertFrom-Json
$plugPkg = Get-Content plugin/package.json -Raw -Encoding UTF8 | ConvertFrom-Json
$ver = $plugPkg.version
if ($rootPkg.version -eq $plugPkg.version) { Ok "root = plugin = $ver" } else { Bad "root($($rootPkg.version)) ≠ plugin($ver)" }
if ((Get-Content CHANGELOG.md -Raw -Encoding UTF8).Contains("## $ver")) { Ok "CHANGELOG 顶部有 $ver" } else { Bad "CHANGELOG 里没有「## $ver」" }
if ((Get-Content plugin/client.js -Raw -Encoding UTF8).Contains($ver)) { Ok "client.js 已注入 $ver" } else { Bad "client.js 里找不到 $ver —— 忘了 python build.py？" }

# ── 2. 双份文件与 docs ──
Head "2. 双份文件（根 ↔ plugin）"
foreach ($f in @('README.md', 'CHANGELOG.md')) {
  if ((Get-FileHash $f).Hash -eq (Get-FileHash "plugin/$f").Hash) { Ok "$f 一致" } else { Bad "$f 根与 plugin 不一致" }
}
foreach ($f in @('关于-文案-v2.md', '群介绍-v1.md', '群公告-v2.md', 'publishing.md', 'about-preview.html')) {
  if ((Get-FileHash "docs/$f").Hash -eq (Get-FileHash "plugin/docs/$f").Hash) { Ok "docs/$f 一致" } else { Bad "docs/$f 根与 plugin 不一致" }
}

# ── 3. 明文凭据残留（复盘第 6 条）──
Head "3. 明文凭据残留"
$patterns = @('npm_[A-Za-z0-9]{30,}', 'skh_[A-Za-z0-9]{10,}', ('_auth' + 'Token=npm_'))
$self = $PSCommandPath
$hits = @()
foreach ($p in $patterns) {
  $hits += Get-ChildItem -Recurse -File -Force -Include *.txt, *.json, *.npmrc, *.log, *.mjs, *.ps1 -ErrorAction SilentlyContinue |
    Where-Object { $_.FullName -notmatch '\\\.git\\' -and $_.FullName -ne $self } |
    Select-String -Pattern $p -List -ErrorAction SilentlyContinue
}
if ($hits.Count -eq 0) { Ok '仓库里没有明文 npm / skillhub 令牌' } else { Bad ('发现明文凭据：' + (($hits | ForEach-Object { $_.Path }) -join ', ')) }
foreach ($f in @("$Repo\_sync\token.txt", "$Repo\_sync\pub.npmrc", "$Repo\_sync\pub2.npmrc")) {
  if (Test-Path $f) { Bad "临时凭据文件还在：$f" }
}

# ── 4. npm 登录态 ──
Head "4. npm 发布凭据"
$who = (& npm whoami --registry=https://registry.npmjs.org 2>&1 | Out-String).Trim()
if ($who -match '^[a-z0-9_-]+$') { Ok "npmjs 已登录：$who" } else { Warn "npmjs 未登录（发 npm 前需要 granular token + 勾 Bypass 2FA）" }
Write-Host "    发布只能用这条（位置参数会被 npm 12 当包名）：" -ForegroundColor DarkGray
Write-Host "      cd plugin; npm publish --access public --registry=https://registry.npmjs.org --userconfig <临时npmrc>" -ForegroundColor DarkGray

# ── 5. SkillHub 双版本 ──
Head "5. SkillHub Skill 版本"
$skillHead = Get-Content SKILL.md -TotalCount 12 -Encoding UTF8
$skillVer = (($skillHead | Select-String '^version:') -replace '^version:\s*', '').Trim()
$targetFile = Join-Path $Repo '_publish\publish-target.json'
if (-not (Test-Path $targetFile)) { Warn "没有 _publish/publish-target.json（skillhub 上传脚本要用）" }
else {
  $cfg = Get-Content $targetFile -Raw -Encoding UTF8 | ConvertFrom-Json
  if ($skillVer -eq $cfg.skillVersion) { Ok "SKILL.md $skillVer = publish-target.json" } else { Bad "SKILL.md($skillVer) ≠ publish-target.json($($cfg.skillVersion))" }
  if (Test-Path $cfg.skillZip) { Ok "zip 在：$(Split-Path $cfg.skillZip -Leaf)" } else { Bad "zip 不存在：$($cfg.skillZip)" }
  if ($cfg.pluginVersion -eq $ver) { Ok "插件版本对齐 $ver" } else { Warn "publish-target.json 的 pluginVersion($($cfg.pluginVersion)) ≠ $ver" }
}
if (Get-Command skillhub -ErrorAction SilentlyContinue) { Ok "skillhub CLI 可用" }
else { Warn 'skillhub CLI 本机没有 → 走浏览器上传（scripts/ego/skillhub-skill.mjs，需先微信扫码登录）' }

# ── 6. 审计 ──
if (-not $SkipTests) {
  Head "6. 审计与自检"
  foreach ($t in @(@('node', 'plugin/test-routes.mjs'), @('node', 'tools/checks/static_scan.mjs'), @('node', 'tools/checks/audit_release.mjs'))) {
    $o = & $t[0] $t[1] 2>&1
    if ($LASTEXITCODE -eq 0) { Ok ($t -join ' ') } else { Bad (($t -join ' ') + " 失败：" + (($o | Select-Object -Last 3) -join ' ')) }
  }
}

# ── 7. GitHub ──
Head "7. GitHub 推送前提"
$px = (& git config --get http.proxy 2>&1 | Out-String).Trim()
if ($px) { Warn "git 全局代理是 $px（历史踩坑：这个代理常是死的）→ 推送要带 -c http.proxy= -c https.proxy= 直连" }
else { Ok 'git 没配全局代理' }
$dirty = (& git status --porcelain 2>&1 | Out-String).Trim()
if ($dirty) { Warn "工作区有未提交改动（发版前先 commit）" } else { Ok '工作区干净' }

# ── 结论 ──
Head "结论"
if ($fail -gt 0) { Write-Host "  ✗ $fail 项硬伤，先修再发" -ForegroundColor Red; exit 1 }
if ($warn -gt 0) { Write-Host "  ! $warn 项提醒（不影响结构，但发之前心里有数）" -ForegroundColor Yellow }
Write-Host "  ✓ 可以发。三平台顺序：git commit/push → tag+Release → npm（cd plugin）→ SkillHub（扫码后跑 ego 脚本）" -ForegroundColor Green
exit 0
