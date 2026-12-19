# -*- coding: utf-8 -*-
"""flow_check.py — 收尾前的“流程凭证”审计（治“调度官自己说走完了”）。

用法：
  python scripts/flow_check.py --tid T-20261215-09 [--dir <工件目录>] [--fast] [--json]

工件约定（**放 repo 外**，免得被当成改动）：
  D:/DSH-Kit/.dsh-work/<tid>/
    01_orig.txt      主人原话（逐字）
    02_task.md       任务单
    03_draft.json    审单判官输出（{"verdict":"PASS",...}）
    04_assert.log    assert.py --log 的输出
    05_review.json   复核判官输出（{"verdict":"PASS",...}）

--fast（快车道）：只查 02_task.md + 04_assert.log（VERDICT: PASS）
退出码：0 = 凭证齐 / 1 = 缺东西
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKROOT = ROOT / ".dsh-work"


def _read(p):
    try:
        return p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--tid", required=True)
    ap.add_argument("--dir", default="")
    ap.add_argument("--fast", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    d = Path(a.dir) if a.dir else (WORKROOT / a.tid)
    missing, ok_list = [], []

    def need(fn, what):
        p = d / fn
        if not p.exists():
            missing.append("%s（缺 %s）" % (fn, what))
            return None
        return p

    p = need("02_task.md", "任务单")
    if p:
        ok_list.append("02_task.md")

    if a.fast:
        pass
    else:
        p = need("01_orig.txt", "主人原话")
        if p:
            ok_list.append("01_orig.txt")
        for fn in ("03_draft.json", "05_review.json"):
            p = need(fn, "判官输出")
            if not p:
                continue
            try:
                obj = json.loads(_read(p))
            except Exception:
                missing.append("%s 不是合法 JSON" % fn)
                continue
            if obj.get("verdict") != "PASS":
                missing.append("%s 的 verdict=%s（不是 PASS）" % (fn, obj.get("verdict")))
            else:
                ok_list.append(fn)

    p = need("04_assert.log", "assert 日志")
    if p:
        t = _read(p)
        if "[assert] VERDICT: PASS" in t:
            ok_list.append("04_assert.log")
        else:
            missing.append("04_assert.log 里没有 '[assert] VERDICT: PASS'")

    res = {"tid": a.tid, "dir": str(d), "fast": a.fast, "ok": not missing,
           "ok_items": ok_list, "missing": missing}
    if a.json:
        print(json.dumps(res, ensure_ascii=False))
    else:
        print("[flow_check] %s  %s" % (a.tid, "PASS" if not missing else "FAIL"))
        for x in ok_list:
            print("  ok   ", x)
        for x in missing:
            print("  MISS ", x)
    return 0 if not missing else 1


if __name__ == "__main__":
    sys.exit(main())
