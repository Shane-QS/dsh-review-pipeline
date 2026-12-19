# -*- coding: utf-8 -*-
"""ledger.py — 账本：每次判官调用记一行 jsonl。

位置：docs/metrics/ledger.jsonl（一行一条 json）
字段：ts / kind / stage / model / task / in_tokens / out_tokens / cost / verdict / code

用法：
  python scripts/ledger.py           # 打印汇总（总花费、按 stage/verdict 统计）
"""
import datetime
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEDGER = ROOT / "docs" / "metrics" / "ledger.jsonl"


def log(**kw):
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    kw.setdefault("ts", datetime.datetime.now().isoformat(timespec="seconds"))
    with open(LEDGER, "a", encoding="utf-8") as f:
        f.write(json.dumps(kw, ensure_ascii=False) + "\n")


def summary():
    if not LEDGER.exists():
        print("账本还没有: %s" % LEDGER); return
    rows = [json.loads(l) for l in LEDGER.read_text(encoding="utf-8").splitlines() if l.strip()]
    cost = sum(float(r.get("cost") or 0) for r in rows)
    print("账本 %s ｜ 共 %d 条 ｜ 总花费 $%.4f" % (LEDGER, len(rows), cost))
    bys = {}
    for r in rows:
        k = (r.get("stage") or r.get("kind") or "?")
        bys.setdefault(k, [0, 0.0])
        bys[k][0] += 1; bys[k][1] += float(r.get("cost") or 0)
    for k, (n, c) in sorted(bys.items()):
        print("  %-10s %3d 条  $%.4f" % (k, n, c))
    v = {}
    for r in rows:
        vv = r.get("verdict") or "?"
        v[vv] = v.get(vv, 0) + 1
    print("  verdict:", v)
    draft = [r for r in rows if r.get("kind") == "judge" and r.get("stage") == "draft"]
    redo = [r for r in draft if r.get("verdict") == "FLAG"
            and r.get("code") in ("DRAFT_MISSING", "DRAFT_OVERREACH")]
    bytask = {}
    for r in rows:
        tk = r.get("task") or "?"
        a = bytask.setdefault(tk, [0, 0.0]); a[0] += 1; a[1] += float(r.get("cost") or 0)
    if bytask:
        print("  按任务:", ", ".join("%s %.4f" % (k, v[1]) for k, v in sorted(bytask.items(), key=lambda x: -x[1][1])[:8]))
    if draft:
        print("  REDO_DRAFT: %d/%d = %.0f%%（审单 DRAFT_MISSING/DRAFT_OVERREACH ÷ 起草总次数；>20%% 考虑换起草模型）"
              % (len(redo), len(draft), 100.0 * len(redo) / len(draft)))


if __name__ == "__main__":
    summary()
