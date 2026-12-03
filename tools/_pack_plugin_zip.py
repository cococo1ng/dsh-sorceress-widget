# -*- coding: utf-8 -*-
"""把 plugin/ 打成保留目录结构的 zip。

  python tools/_pack_plugin_zip.py
出 _publish/dsh-sorceress-widget-<version>.zip
"""
import json
import os
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLUGIN = os.path.join(ROOT, "plugin")
OUT_DIR = os.path.join(ROOT, "_publish")

pkg = json.load(open(os.path.join(PLUGIN, "package.json"), encoding="utf-8"))
version = pkg["version"]
name = pkg["name"]
out = os.path.join(OUT_DIR, f"{name}-{version}.zip")

os.makedirs(OUT_DIR, exist_ok=True)
count = 0
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
    for base, _dirs, files in os.walk(PLUGIN):
        for fname in files:
            full = os.path.join(base, fname)
            # 相对 plugin/ 的路径，zip 里不带 plugin/ 前缀
            arc = os.path.relpath(full, PLUGIN).replace("\\", "/")
            zf.write(full, arc)
            count += 1
size = os.path.getsize(out)
print(f"{out}")
print(f"  {count} files, {size / 1024 / 1024:.1f} MB")
