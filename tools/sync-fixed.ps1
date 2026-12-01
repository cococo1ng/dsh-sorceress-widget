<#
.SYNOPSIS
  把外部「修复包」（zip 或已解压目录）同步进本地 sorceress-widget 仓库，并按需升版 + 更新插件信息。

.DESCRIPTION
  0 字节包、空压缩包、找不到插件根、包内没有 package.json —— 一律在动手前拦下，退出码非 0，
  不碰仓库一个字节。这是 2026-12-01「tare 修复包导出成 0 字节」那次踩出来的前置闸。

  流程：
    1. 校验源（存在 / 非 0 字节 / ZIP 头 PK / 条目数 > 0 / 找得到 plugin 根）
    2. 解开到 _sync\in-<时间戳>/
    3. git diff --no-index --stat 出差异总表（新增 / 修改 / 只在本地）
    4. -Apply 才覆盖；-Prune 才删「只在本地」的文件
    5. 构建 python build.py
    6. 验收 node plugin/test-routes.mjs + tools/checks/static_scan.mjs + tools/checks/audit_release.mjs
    7. -Bump patch|minor|major 升版：改 root/plugin 的 package.json → 顶部插 CHANGELOG 段 →
       同步 README/CHANGELOG/docs 到 plugin/ → 群介绍版本号 → 再 build 一次（client.js 里的版本号靠 build 打）
    8. 写 _sync\last-sync.json 记账

.EXAMPLE
  # 只看差异，不动仓库
  pwsh -NoProfile -File tools\sync-fixed.ps1 -Source 'D:\...\dsh-sorceress-widget-fixed.zip'

.EXAMPLE
  # 真同步 + 升 patch 版
  pwsh -NoProfile -File tools\sync-fixed.ps1 -Source 'D:\...\fixed.zip' -Apply -Bump patch
#>
[CmdletBinding()]
param(
  [string]$Source = 'D:\Users\Administrator\Desktop\dsh-sorceress-widget-fixed.zip',
  [string]$Repo,
  [ValidateSet('patch', 'minor', 'major', 'none')][string]$Bump = 'none',
  [switch]$Apply,
  [switch]$Prune,
  [switch]$ForcePrune,
  [switch]$StrictBytes,
  [switch]$SkipTests
)

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.IO.Compression.FileSystem | Out-Null

if (-not $Repo) { $Repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path }
$Repo = (Resolve-Path $Repo).Path

$EXCLUDE = @('.git', 'node_modules', '_sync', '_publish', '_verify', '__pycache__', '.dsh', 'dist')

function Say($msg, $color = 'Gray') { Write-Host $msg -ForegroundColor $color }
function Die($msg, $code) { Say "✗ $msg" 'Red'; exit $code }

function Get-RelFiles([string]$root, [string[]]$exclude) {
  $out = New-Object System.Collections.Generic.List[string]
  $rootLen = $root.TrimEnd('\').Length + 1
  Get-ChildItem -LiteralPath $root -Recurse -File -Force -ErrorAction SilentlyContinue | ForEach-Object {
    $rel = $_.FullName.Substring($rootLen)
    $parts = $rel -split '\\'
    $hit = $false
    foreach ($p in $parts) { if ($exclude -contains $p) { $hit = $true; break } }
    if (-not $hit) { $out.Add($rel) }
  }
  return $out
}

# ── 1. 校验源 ──
if (-not (Test-Path -LiteralPath $Source)) { Die "源不存在：$Source" 2 }
$item = Get-Item -LiteralPath $Source
Say "源：$($item.FullName)"
Say ("    {0}  {1} 字节  {2}" -f $item.LastWriteTime, $item.Length, $(if ($item.PSIsContainer) { '目录' } else { '文件' }))

$stage = Join-Path $Repo ('_sync\in-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))

if ($item.PSIsContainer) {
  $srcRoot = $item.FullName
  Say '源是目录，直接比对（不复制）'
}
else {
  if ($item.Length -eq 0) { Die '源包 0 字节：导出/压缩那一步没写成功，里面没有任何东西可同步。重新导出一遍再来。' 3 }
  $fs = [System.IO.File]::OpenRead($item.FullName)
  try {
    $buf = New-Object byte[] 4
    $n = $fs.Read($buf, 0, 4)
  }
  finally { $fs.Close() }
  $sig = ($buf[0..([Math]::Max($n - 1, 0))] | ForEach-Object { $_.ToString('X2') }) -join ' '
  if ($n -lt 2 -or $buf[0] -ne 0x50 -or $buf[1] -ne 0x4B) { Die "不是 ZIP（头字节 $sig）。如果是 tar/tgz，先解开或换 zip 再跑。" 3 }
  try { $zip = [System.IO.Compression.ZipFile]::OpenRead($item.FullName) }
  catch { Die "ZIP 打不开（可能截断/损坏）：$($_.Exception.Message)" 3 }
  $cnt = $zip.Entries.Count
  $zip.Dispose()
  Say "   ZIP 条目：$cnt"
  if ($cnt -eq 0) { Die '空 ZIP（0 个条目）。重新导出。' 3 }

  New-Item -ItemType Directory -Force -Path $stage | Out-Null
  try {
    [System.IO.Compression.ZipFile]::ExtractToDirectory($item.FullName, $stage, [System.Text.Encoding]::UTF8)
  }
  catch { Die "解压失败：$($_.Exception.Message)" 4 }
  $srcRoot = $stage
  Say "   已解开到：$stage"
}

# ── 2. 找插件根（含 name=dsh-sorceress-widget 的 package.json，取最浅那层）──
$pkgHits = Get-ChildItem -LiteralPath $srcRoot -Recurse -File -Force -Filter 'package.json' -ErrorAction SilentlyContinue |
  Where-Object { $_.FullName -notmatch '\\node_modules\\' } |
  ForEach-Object {
    try { $j = Get-Content -LiteralPath $_.FullName -Raw -Encoding UTF8 | ConvertFrom-Json } catch { return }
    if ($j.name -eq 'dsh-sorceress-widget') { [pscustomobject]@{ Path = $_.FullName; Rel = $_.FullName.Substring($srcRoot.Length); Version = $j.version } }
  } | Sort-Object { $_.Rel.Length }
if (-not $pkgHits) { Die "包里找不到 name=dsh-sorceress-widget 的 package.json —— 不是这个插件的包，或者包结构变了。" 5 }
$pkgHit = @($pkgHits)[0]
$srcRepo = Split-Path -Parent $pkgHit.Path
Say "   插件根：$srcRepo（包内版本 $($pkgHit.Version)）" 'Cyan'

$localVer = (Get-Content -LiteralPath (Join-Path $Repo 'plugin\package.json') -Raw -Encoding UTF8 | ConvertFrom-Json).version
Say "   本地版本：$localVer"

# ── 3. 差异总表（逐文件哈希；文本按「归一化换行」比对，避免 CRLF/LF 噪声）──
Say "`n── 差异 ──" 'Cyan'
$TEXTEXT = @('.js', '.mjs', '.cjs', '.json', '.md', '.html', '.css', '.py', '.yml', '.yaml', '.ps1', '.txt', '.gitignore', '.sample', '')
function Get-CmpHash([string]$path) {
  $ext = [System.IO.Path]::GetExtension($path).ToLower()
  if (-not $StrictBytes -and ($TEXTEXT -contains $ext)) {
    $t = [System.Text.Encoding]::UTF8.GetString([System.IO.File]::ReadAllBytes($path)).Replace("`r`n", "`n")
    $sha = [System.Security.Cryptography.SHA256]::Create()
    return [Convert]::ToHexString($sha.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($t)))
  }
  return (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash
}
function Save-Norm([string]$path, [string]$dest) {
  $d = Split-Path -Parent $dest
  if (-not (Test-Path -LiteralPath $d)) { New-Item -ItemType Directory -Force -Path $d | Out-Null }
  $ext = [System.IO.Path]::GetExtension($path).ToLower()
  if ($TEXTEXT -contains $ext) {
    $t = [System.Text.Encoding]::UTF8.GetString([System.IO.File]::ReadAllBytes($path)).Replace("`r`n", "`n")
    [System.IO.File]::WriteAllText($dest, $t, (New-Object System.Text.UTF8Encoding($false)))
  }
  else { Copy-Item -LiteralPath $path -Destination $dest -Force }
}

$srcFiles = Get-RelFiles $srcRepo $EXCLUDE
$dstFiles = Get-RelFiles $Repo $EXCLUDE
$srcRaw = @{}; $dstRaw = @{}; $srcCmp = @{}; $dstCmp = @{}
foreach ($r in $srcFiles) { $p = Join-Path $srcRepo $r; $srcRaw[$r] = (Get-FileHash -LiteralPath $p -Algorithm SHA256).Hash; $srcCmp[$r] = Get-CmpHash $p }
foreach ($r in $dstFiles) { $p = Join-Path $Repo $r; $dstRaw[$r] = (Get-FileHash -LiteralPath $p -Algorithm SHA256).Hash; $dstCmp[$r] = Get-CmpHash $p }

$addedList = @($srcFiles | Where-Object { -not $dstRaw.ContainsKey($_) })
$byteChanged = @($srcFiles | Where-Object { $dstRaw.ContainsKey($_) -and $dstRaw[$_] -ne $srcRaw[$_] })
$eolOnly = @($byteChanged | Where-Object { $dstCmp[$_] -eq $srcCmp[$_] })
$changedList = @($byteChanged | Where-Object { $dstCmp[$_] -ne $srcCmp[$_] })
$removedList = @($dstFiles | Where-Object { -not $srcRaw.ContainsKey($_) })

Say ("   真改动 {0} · 仅换行不同 {1} · 新增 {2} · 只在本地 {3}" -f $changedList.Count, $eolOnly.Count, $addedList.Count, $removedList.Count) 'White'
if ($eolOnly.Count -gt 0) { Say "   （仅换行不同的文件默认不动；要逐字节覆盖加 -StrictBytes）" 'DarkGray' }

$tmpRoot = Join-Path ([System.IO.Path]::GetTempPath()) ('srs-diff-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
$linesBudget = 40
$report = New-Object System.Collections.Generic.List[string]
foreach ($rel in ($changedList + $addedList)) {
  $tag = if ($dstRaw.ContainsKey($rel)) { 'M' } else { 'A' }
  $srcPath = Join-Path $srcRepo $rel
  $stat = ''
  if ($tag -eq 'M' -and $linesBudget -gt 0) {
    Save-Norm $srcPath (Join-Path $tmpRoot "a\$rel")
    Save-Norm (Join-Path $Repo $rel) (Join-Path $tmpRoot "b\$rel")
    $num = & git --no-pager diff --no-index --numstat --no-color -- (Join-Path $tmpRoot "a\$rel") (Join-Path $tmpRoot "b\$rel") 2>$null
    if ($num -match '^(\d+)\s+(\d+)') { $stat = "  +$($Matches[1]) -$($Matches[2])" }
    $linesBudget--
  }
  $line = "{0} {1,-58}{2,10} B{3}" -f $tag, $rel, (Get-Item -LiteralPath $srcPath).Length, $stat
  $report.Add($line)
  if ($report.Count -le 60) { Say "   $line" $(if ($tag -eq 'A') { 'Green' } else { 'Yellow' }) }
}
if ($report.Count -gt 60) { Say "   ……（共 $($report.Count) 个文件，完整清单见 _sync\last-diff.txt）" }
$report.AddRange([string[]]@($eolOnly | ForEach-Object { "E $_（仅换行）" }))
if ($removedList.Count -gt 0) {
  Say "   只在本地（-Prune 才会删）：$($removedList.Count) 个 —— $(($removedList | Select-Object -First 8) -join ', ')$(if($removedList.Count -gt 8){' …'})" 'DarkMagenta'
}
if ($report.Count -eq 0 -and $removedList.Count -eq 0) { Say '   两边完全一致，没有要同步的内容。' 'Yellow' }
if ($removedList.Count -gt 20) {
  Say ("   注意：源包缺本地 {0} 个文件 —— 如果它是「只装了改动文件」的包，正常；-Prune 会把这些全删掉，别乱加。" -f $removedList.Count) 'DarkMagenta'
}

New-Item -ItemType Directory -Force -Path (Join-Path $Repo '_sync') | Out-Null
$report + "`n--- only-local ($($removedList.Count)) ---" + $removedList |
  Set-Content -LiteralPath (Join-Path $Repo '_sync\last-diff.txt') -Encoding UTF8
if (Test-Path -LiteralPath $tmpRoot) { Remove-Item -LiteralPath $tmpRoot -Recurse -Force -ErrorAction SilentlyContinue }

if (-not $Apply) {
  Say "`n（只做了比对。要真同步加 -Apply；版本号跟包里的走，别再乱升）" 'Yellow'
  exit 0
}

# ── 4. 覆盖（只覆盖真改动 + 新增；-StrictBytes 时连仅换行的也覆盖）──
$added = 0; $changed = 0; $removed = 0
$toCopy = if ($StrictBytes) { @($byteChanged) + @($addedList) } else { @($changedList) + @($addedList) }
foreach ($rel in $toCopy) {
  $from = Join-Path $srcRepo $rel
  $to = Join-Path $Repo $rel
  $exists = Test-Path -LiteralPath $to
  $dir = Split-Path -Parent $to
  if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
  Copy-Item -LiteralPath $from -Destination $to -Force
  if ($exists) { $changed++ } else { $added++ }
}
if ($Prune) {
  if ($removedList.Count -gt 50 -and -not $ForcePrune) {
    Die "拒绝 Prune：源包比本地少 $($removedList.Count) 个文件，很像「只装了改动文件」的包，删了就没了。确认真要删加 -ForcePrune。" 8
  }
  foreach ($rel in $dstFiles) {
    if ($srcFiles -notcontains $rel -and (Test-Path -LiteralPath (Join-Path $Repo $rel))) {
      Remove-Item -LiteralPath (Join-Path $Repo $rel) -Force
      $removed++
    }
  }
}
Say "`n覆盖完成：新增 $added / 修改 $changed / 删除 $removed" 'Green'

# ── 5. 构建 ──
Say "`n── build ──" 'Cyan'
Push-Location $Repo
try {
  & python build.py 2>&1 | Select-Object -Last 20 | ForEach-Object { Say "   $_" }
  if ($LASTEXITCODE -ne 0) { Die 'python build.py 失败，先修构建再继续。' 6 }
}
finally { Pop-Location }

# ── 6. 验收 ──
$testResults = @()
if (-not $SkipTests) {
  Say "`n── 验收 ──" 'Cyan'
  foreach ($t in @(@('node', 'plugin/test-routes.mjs'), @('node', 'tools/checks/static_scan.mjs'), @('node', 'tools/checks/audit_release.mjs'))) {
    Push-Location $Repo
    try {
      $o = & $t[0] $t[1] 2>&1
      $code = $LASTEXITCODE
    }
    finally { Pop-Location }
    $testResults += [pscustomobject]@{ cmd = ($t -join ' '); code = $code }
    Say ("   {0,-40} {1}" -f ($t -join ' '), $(if ($code -eq 0) { 'PASS' } else { "FAIL($code)" })) $(if ($code -eq 0) { 'Green' } else { 'Red' })
    if ($code -ne 0) { ($o | Select-Object -Last 12) | ForEach-Object { Say "      $_" 'DarkYellow' } }
  }
}

# ── 7. 升版 + 插件信息 ──
if ($Bump -ne 'none') {
  Say "`n── 升版（$Bump）──" 'Cyan'
  $oldVer = $localVer
  $parts = $oldVer.Split('.')
  $major = [int]$parts[0]; $minor = [int]$parts[1]; $patch = [int]$parts[2]
  switch ($Bump) {
    'major' { $major++; $minor = 0; $patch = 0 }
    'minor' { $minor++; $patch = 0 }
    'patch' { $patch++ }
  }
  $newVer = "$major.$minor.$patch"
  foreach ($p in @('package.json', 'plugin\package.json')) {
    $f = Join-Path $Repo $p
    $txt = [System.IO.File]::ReadAllText($f, [System.Text.Encoding]::UTF8)
    $txt = [regex]::Replace($txt, '"version"\s*:\s*"' + [regex]::Escape($oldVer) + '"', '"version": "' + $newVer + '"', 1)
    [System.IO.File]::WriteAllText($f, $txt, (New-Object System.Text.UTF8Encoding($false)))
  }
  $today = Get-Date -Format 'yyyy-MM-dd'
  $cl = Join-Path $Repo 'CHANGELOG.md'
  $clTxt = [System.IO.File]::ReadAllText($cl, [System.Text.Encoding]::UTF8)
  $srcLeaf = Split-Path -Leaf $Source
  $entry = "## $newVer — $today`n`n**同步外部修复包。**`n`n- 源包：$srcLeaf`n- 同步：新增 $added / 修改 $changed / 删除 $removed 个文件；逐文件清单见 _sync/last-diff.txt`n- 构建 python build.py 通过；验收记录见 _sync/last-sync.json`n`n"
  $clTxt = $clTxt -replace '(?m)^# CHANGELOG\r?\n(\s*\r?\n)?', ("# CHANGELOG`n" + "`n" + $entry)
  [System.IO.File]::WriteAllText($cl, $clTxt, (New-Object System.Text.UTF8Encoding($false)))

  # 双份文件 + 5 份 docs 同步到 plugin/
  foreach ($f in @('README.md', 'CHANGELOG.md')) { Copy-Item -LiteralPath (Join-Path $Repo $f) -Destination (Join-Path $Repo ('plugin\' + $f)) -Force }
  foreach ($f in @('关于-文案-v2.md', '群介绍-v1.md', '群公告-v2.md', 'publishing.md', 'about-preview.html')) {
    $s = Join-Path $Repo ('docs\' + $f); $d = Join-Path $Repo ('plugin\docs\' + $f)
    if (Test-Path -LiteralPath $s) { Copy-Item -LiteralPath $s -Destination $d -Force }
  }
  # 群介绍里的版本号
  $qj = Join-Path $Repo 'docs\群介绍-v1.md'
  if (Test-Path -LiteralPath $qj) {
    $t = [System.IO.File]::ReadAllText($qj, [System.Text.Encoding]::UTF8).Replace($oldVer, $newVer)
    [System.IO.File]::WriteAllText($qj, $t, (New-Object System.Text.UTF8Encoding($false)))
    Copy-Item -LiteralPath $qj -Destination (Join-Path $Repo 'plugin\docs\群介绍-v1.md') -Force
  }
  Say "   $oldVer → $newVer（root / plugin / CHANGELOG / 群介绍 / plugin 双份已同步）" 'Green'

  # 版本号变了必须重建，client.js 的 srs-style-<版本> 靠 build 打
  Push-Location $Repo
  try {
    & python build.py 2>&1 | Select-Object -Last 8 | ForEach-Object { Say "   $_" }
    if ($LASTEXITCODE -ne 0) { Die '升版后 build 失败。' 7 }
    $o = & node tools/checks/audit_release.mjs 2>&1; $c = $LASTEXITCODE
  }
  finally { Pop-Location }
  Say ("   升版后 audit_release：{0}" -f $(if ($c -eq 0) { 'PASS' } else { 'FAIL —— 看上面输出' })) $(if ($c -eq 0) { 'Green' } else { 'Red' })
  if ($c -ne 0) { ($o | Select-Object -Last 15) | ForEach-Object { Say "      $_" 'DarkYellow' } }
}

# ── 8. 记账 ──
$rec = [pscustomobject]@{
  at           = (Get-Date).ToString('s')
  source       = $item.FullName
  sourceBytes  = $item.Length
  srcVersion   = $pkgHit.Version
  localVersion = $localVer
  bump         = $Bump
  added        = $added
  changed      = $changed
  removed      = $removed
  tests        = $testResults
}
$recPath = Join-Path $Repo '_sync\last-sync.json'
$rec | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $recPath -Encoding UTF8
Say "`n记账：$recPath" 'Cyan'
Say '完成。' 'Green'
exit 0
