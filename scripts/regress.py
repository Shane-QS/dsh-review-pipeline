# -*- coding: utf-8 -*-
"""regress.py — 配置变更必回归（Anthropic SDLC：配置享受代码同等待遇）。

用法：
  python scripts/regress.py --quick        # 跑 tests/（秒级、0 token）
  python scripts/regress.py --golden       # 跑 judge_golden --k 3，写 latest.json
  python scripts/regress.py --check-fresh  # 当前判官 prompt/golden 是否与 latest.json 一致
  python scripts/regress.py --all          # quick + check-fresh

退出码：0 = 过 / 1 = 不过
"""
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = ROOT / "docs" / "golden" / "judge-golden.json"
LATEST = ROOT / "docs" / "golden" / "latest.json"
sys.path.insert(0, str(ROOT / "scripts"))


def prompt_sha():
    import judge
    return judge.prompt_sha()


def golden_sha():
    return hashlib.sha256(GOLDEN.read_bytes()).hexdigest()


def run_quick():
    cmd = [sys.executable, "-X", "utf8", "-m", "pytest", "tests", "-q"]
    print("[regress] quick:", " ".join(cmd))
    r = subprocess.run(cmd, cwd=str(ROOT))
    return r.returncode


def run_golden(k=3):
    cmd = [sys.executable, "-X", "utf8", str(ROOT / "scripts" / "judge_golden.py"), "--k", str(k)]
    print("[regress] golden:", " ".join(cmd))
    r = subprocess.run(cmd, cwd=str(ROOT))
    return r.returncode


def check_fresh():
    if not LATEST.exists():
        print("[regress] 没有 docs/golden/latest.json —— 先跑 --golden"); return 1
    try:
        d = json.loads(LATEST.read_text(encoding="utf-8"))
    except Exception as e:
        print("[regress] latest.json 读不了:", e); return 1
    ok = True
    if d.get("prompt_sha") != prompt_sha():
        print("[regress] prompt 变了（latest.prompt_sha != 当前）→ 请跑 judge_golden.py --k 3 再提交")
        ok = False
    if d.get("golden_sha") != golden_sha():
        print("[regress] golden 题集变了 → 请跑 judge_golden.py --k 3 再提交")
        ok = False
    try:
        n_cases = len(json.loads(GOLDEN.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        n_cases = None
    if n_cases is not None:
        if d.get("n") != n_cases:
            print(f"[regress] latest 不是全题（n={d.get('n')}，题数={n_cases}）→ 请重跑 golden")
            ok = False
        if d.get("ok") != d.get("n"):
            print(f"[regress] latest 不是全过（ok={d.get('ok')} n={d.get('n')}）→ 请重跑 golden")
            ok = False
    if ok:
        print("[regress] fresh ✓  prompt_sha=%s  golden_sha=%s"
              % (prompt_sha()[:12], golden_sha()[:12]))
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--golden", action="store_true")
    ap.add_argument("--check-fresh", action="store_true")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--k", type=int, default=3)
    a = ap.parse_args(argv)

    rc = 0
    if a.quick or a.all:
        rc |= run_quick()
    if a.golden:
        rc |= run_golden(a.k)
    if a.check_fresh or a.all:
        rc |= check_fresh()
    if not (a.quick or a.golden or a.check_fresh or a.all):
        ap.print_help()
    return rc


if __name__ == "__main__":
    sys.exit(main())
# pre-commit hook smoke 2026-12-20
