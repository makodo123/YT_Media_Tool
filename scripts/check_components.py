"""檢查隨附元件是否為最新、有沒有已知漏洞；每次發布前與安全審查時執行（只讀取公開資料，不修改檔案）。

用法：python scripts/check_components.py

- Python：.python-version 與「有 Windows 版本」的同系列最新版比較。Python 某系列進入只修安全問題的階段後，
  不再提供 Windows 版本（例如 3.12 停在 3.12.10），隨附的 OpenSSL 也會一起過時：此時要改用較新的系列。
- PyPI 套件：requirements-lock.txt（含間接相依）與最新版比較，並查詢 OSV 漏洞資料庫。
- FFmpeg 不在此檢查：見 packaging/ffmpeg_manifest.json 與 ffmpeg-candidates.yml。
"""

from __future__ import annotations

import json
import re
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
PYTHON_MANIFEST = "https://raw.githubusercontent.com/actions/python-versions/main/versions-manifest.json"


def fetch(url: str, body: dict[str, Any] | None = None) -> Any:
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json", "User-Agent": "component-check"}
    request = urllib.request.Request(url, data, headers)  # noqa: S310 - 都是本檔案中固定的 https 網址
    with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
        return json.load(response)


def version_key(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in text.split("."))


def newest_python(manifest: list[dict[str, Any]], series: str, windows: bool) -> str:
    """某系列（例如「3.14」）的最新正式版；windows：只看有 Windows 64 位元版本的。"""
    found = [r["version"] for r in manifest if r.get("stable") and r["version"].startswith(series + ".")
             and (not windows or any(f["platform"] == "win32" and f["arch"] == "x64" for f in r["files"]))]
    return max(found, key=version_key, default="")


def python_problems(pinned: str, manifest: list[dict[str, Any]]) -> list[str]:
    series = pinned.rsplit(".", 1)[0]
    windows, source = newest_python(manifest, series, True), newest_python(manifest, series, False)
    problems = []
    if windows and version_key(windows) > version_key(pinned):
        problems.append(f"Python {pinned} 有新版 {windows}：更新 .python-version 與 THIRD_PARTY_NOTICES.md")
    if source and windows and version_key(source) > version_key(windows):
        problems.append(f"Python {series} 已停止提供 Windows 版本（停在 {windows}，修正已到 {source}）："
                        "請改用較新的系列")
    return problems


def locked_packages() -> list[tuple[str, str]]:
    text = (ROOT / "requirements-lock.txt").read_text(encoding="utf-8")
    return re.findall(r"^([A-Za-z0-9_.\-]+)(?:\[[^\]]*\])?==([^\s;\\]+)", text, re.MULTILINE)


def main() -> int:
    pinned = (ROOT / ".python-version").read_text(encoding="utf-8").strip()
    problems = python_problems(pinned, fetch(PYTHON_MANIFEST))
    packages = locked_packages()
    with ThreadPoolExecutor(10) as pool:
        latest = list(pool.map(lambda p: fetch(f"https://pypi.org/pypi/{p[0]}/json")["info"]["version"], packages))
    problems += [f"{name} {version} 有新版 {new}" for (name, version), new in zip(packages, latest, strict=True)
                 if version != new]
    queries = [{"package": {"name": name, "ecosystem": "PyPI"}, "version": version} for name, version in packages]
    results = fetch("https://api.osv.dev/v1/querybatch", {"queries": queries})["results"]
    problems += [f"{name} {version} 有已知漏洞：{', '.join(v['id'] for v in result['vulns'])}"
                 for (name, version), result in zip(packages, results, strict=True) if result.get("vulns")]
    print(f"Python {pinned}、{len(packages)} 個套件")
    print("\n".join(f"⚠ {problem}" for problem in problems) or "Python 與套件都是最新版，套件沒有已知漏洞")
    print("注意：Python 本身的漏洞不在檢查範圍，只能確認已是最新的 Windows 版本")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    raise SystemExit(main())
