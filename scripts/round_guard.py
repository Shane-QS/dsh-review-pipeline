# -*- coding: utf-8 -*-
"""round_guard.py — 保险丝：轮数计数 + 单任务成本上限 + 额度查询。

用法：
  python scripts/round_guard.py --task <id> --begin    # 开工：记当前 OpenRouter usage，rounds=0
  python scripts/round_guard.py --task <id> --bump     # 一轮结束：rounds+1；>2 → 熔断（exit 3）
  python scripts/round_guard.py --task <id> --check    # 看状态 + 有没有超支（超支 exit 4）
  python scripts/round_guard.py --credits             # 看余额

状态文件：docs/metrics/rounds.json
成本上限：默认 $1.0/任务（--cap 可改）——用 OpenRouter 总 usage 的差值算
"""
import argparse
import datetime as dt
import json
import os
import sys
import urllib.request
import winreg
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
F = ROOT / "docs" / "metrics" / "rounds.json"
DEFAULT_CAP = 1.0
MAX_ROUNDS = 2


def rounds_path():
    """rounds.json 路径：DSH_LEDGER 有值时用其同目录下的 rounds.json，默认不变。"""
    env = (os.environ.get("DSH_LEDGER") or "").strip()
    if env:
        return Path(env).parent / "rounds.json"
    return F


def credits():
    k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                       r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")
    key = winreg.QueryValueEx(k, "OPENROUTER_API_KEY")[0]
    req = urllib.request.Request("https://openrouter.ai/api/v1/credits",
                                 headers={"Authorization": "Bearer " + key})
    d = json.load(urllib.request.urlopen(req, timeout=30))["data"]
    return float(d.get("total_usage") or 0), float(d.get("total_credits") or 0)


def load():
    p = rounds_path()
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def save(d):
    p = rounds_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", default="")
    ap.add_argument("--begin", action="store_true")
    ap.add_argument("--bump", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--credits", action="store_true")
    ap.add_argument("--cap", type=float, default=DEFAULT_CAP)
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)

    try:
        usage, total = credits()
    except Exception as e:
        print("读 OpenRouter 额度失败:", type(e).__name__, str(e)[:150]); return 2

    if a.credits:
        print("usage=$%.4f credits=$%.2f 余额=$%.2f" % (usage, total, total - usage)); return 0

    if not a.task:
        ap.print_help(); return 1

    d = load()
    if a.begin:
        if a.task in d and not a.force:
            print("[guard] %s 已有记录（rounds=%s）—— 不许 --begin 重置；要重来加 --force" % (a.task, d[a.task].get("rounds")))
            return 1
        d[a.task] = {"rounds": 0, "start_usage": usage,
                     "ts": dt.datetime.now().isoformat(timespec="seconds")}
        save(d); print("[guard] begin %s  start_usage=$%.4f" % (a.task, usage)); return 0

    if a.task not in d:
        print("[guard] 没有这个任务的记录（先 --begin）:", a.task); return 1

    t = d[a.task]
    if a.bump:
        t["rounds"] = int(t.get("rounds", 0)) + 1
        save(d)
        print("[guard] %s rounds=%d" % (a.task, t["rounds"]))
        if t["rounds"] > MAX_ROUNDS and not a.force:
            print("[guard] 第 %d 轮（>%d）——该你拍板了：要继续就 --bump --force" % (t["rounds"], MAX_ROUNDS))
            return 3
        return 0

    if a.check:
        spent = usage - float(t.get("start_usage") or 0)
        print("[guard] %s rounds=%d spent=$%.4f cap=$%.2f" % (a.task, t.get("rounds", 0), spent, a.cap))
        if spent > a.cap:
            print("[guard] 超预算（$%.4f > $%.2f）——该你拍板了，不是自动杀" % (spent, a.cap)); return 4
        return 0

    print(json.dumps(t, ensure_ascii=False)); return 0


if __name__ == "__main__":
    sys.exit(main())
