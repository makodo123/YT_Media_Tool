"""反覆執行測試並隨機插入延遲（tests/jitter.py），找出偶爾才會失敗的測試。

用法：python scripts/stability_check.py [--core 次數] [--gui 次數] [--jobs 同時執行數] [--shard 第幾份/共幾份]

任何一次失敗就以結束碼 1 結束，並列出每個失敗測試的次數與種子（YTMT_JITTER_SEED，可用來重現）。
不含 tests/integration（使用真正的 FFmpeg，時間長，由一般測試涵蓋）。
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUITES = {
    "核心": ["--ignore=tests/test_gui.py", "--ignore=tests/integration"],
    "GUI": ["tests/test_gui.py"],
}


def run_once(suite: str, seed: int, work: Path) -> tuple[str, int, int, str]:
    env = {**os.environ, "YTMT_JITTER_SEED": str(seed), "QT_QPA_PLATFORM": "offscreen", "PYTHONUTF8": "1"}
    index = list(SUITES).index(suite)
    command = [sys.executable, "-m", "pytest", "-q", "-p", "tests.jitter", "-p", "no:cacheprovider",
               f"--basetemp={work / f'{index}_{seed}'}", *SUITES[suite]]
    result = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8",
                            errors="replace", timeout=900, check=False)
    return suite, seed, result.returncode, result.stdout + result.stderr


def plan(core: int, gui: int, shard: str = "1/1") -> list[tuple[str, int]]:
    """要執行的（測試, 種子）；shard 為「第幾份/共幾份」，所有份合起來就是全部。時間較長的 GUI 排在前面。"""
    match = re.fullmatch(r"(\d+)/(\d+)", shard)
    if not match or not 1 <= int(match[1]) <= int(match[2]):
        raise ValueError(f"--shard 格式不正確：{shard}（例如 1/3）")
    runs = [("GUI", s) for s in range(1, gui + 1)] + [("核心", s) for s in range(1, core + 1)]
    return runs[int(match[1]) - 1::int(match[2])]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core", type=int, default=10)
    parser.add_argument("--gui", type=int, default=6)
    parser.add_argument("--jobs", type=int, default=max(1, min(4, os.cpu_count() or 1)))
    parser.add_argument("--shard", default="1/1")
    args = parser.parse_args()
    runs = plan(args.core, args.gui, args.shard)
    failures: dict[str, list[int]] = defaultdict(list)
    details: dict[str, str] = {}
    with tempfile.TemporaryDirectory(prefix="ytmt_stability_", ignore_cleanup_errors=True) as work, \
            ThreadPoolExecutor(args.jobs) as pool:
        for suite, seed, code, output in pool.map(lambda r: run_once(*r, Path(work)), runs):
            summary = output.strip().splitlines()[-1] if output.strip() else "沒有輸出"
            print(f"{suite} 種子 {seed}：{summary}", flush=True)
            names = re.findall(r"^(?:FAILED|ERROR) (\S+)", output, re.MULTILINE)
            if code and not names:
                names = [f"{suite}（結束碼 {code}）"]
            for name in dict.fromkeys(names):
                failures[name].append(seed)
                details.setdefault(name, output[-3000:])
    for name, seeds in failures.items():
        text = f"{len(seeds)} 次失敗，種子 {seeds}\n{details[name]}"
        escaped = text.replace("%", "%25").replace("\r", "").replace("\n", "%0A")
        print(f"::error title=不穩定的測試 {name}::{escaped}")
    print(f"共執行 {len(runs)} 次，不穩定的測試 {len(failures)} 個")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
