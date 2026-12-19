# -*- coding: utf-8 -*-
"""run_with_guard.py — 跑外部命令：**无进展检测** + 硬上限（不搞一刀切）。

用法：
  python scripts/run_with_guard.py --log <log.txt> [--no-progress 180] [--hard 1800] -- <cmd> [args...]

规则：
  · 每 5 秒看日志有没有变长（= 有没有进展）
  · 连续 no-progress 秒没新内容 → 视为卡死 → 掐（exit 125）
  · 总时长到 hard → 兜底掐（exit 124）
  · 被掐时**不动工作区**：AI 改过的文件还在 → 可以看改到哪了、接着干，不白花
"""
import argparse
import subprocess
import sys
import time
from pathlib import Path


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", required=True)
    ap.add_argument("--no-progress", type=int, default=180)
    ap.add_argument("--hard", type=int, default=1800)
    ap.add_argument("cmd", nargs=argparse.REMAINDER)
    a = ap.parse_args(argv)
    cmd = a.cmd[1:] if a.cmd and a.cmd[0] == "--" else a.cmd
    if not cmd:
        ap.error("need -- <cmd>")

    log = Path(a.log)
    log.parent.mkdir(parents=True, exist_ok=True)
    f = open(log, "wb")
    p = subprocess.Popen(cmd, stdout=f, stderr=subprocess.STDOUT)
    t0 = time.time()
    last = t0
    last_size = 0
    try:
        while p.poll() is None:
            time.sleep(5)
            size = log.stat().st_size if log.exists() else 0
            now = time.time()
            if size != last_size:
                last_size = size
                last = now
            if now - last > a.no_progress:
                print("[guard] 无进展 %ds（日志不再变长）→ 掐掉；工作区改动保留，可接着干" % a.no_progress)
                p.kill()
                return 125
            if now - t0 > a.hard:
                print("[guard] 到硬上限 %ds → 掐掉；工作区改动保留，可接着干" % a.hard)
                p.kill()
                return 124
    finally:
        f.close()
    return p.returncode


if __name__ == "__main__":
    sys.exit(main())
