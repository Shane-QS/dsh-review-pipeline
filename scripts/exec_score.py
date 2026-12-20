"""执行层（执行器）错误台账 + 月度打分。

事件文件 docs/metrics/exec_errors.jsonl：
  {"ts": ISO, "month": "YYYY-MM", "model": id, "task": tid, "severity": 1|2|3, "note": "..."}

分数（每 model 每月） = max(0, 100 - Σ severity×10)
阈值：LOW_SCORE=60、MONTH_ERROR_LIMIT=5（可 --low / --limit 覆盖）
  --add ... 写一条；若本月该模型超阈值 → 打印 ⚠ 自动提示
  --report [--month] [--json]
  --check [--month]  → 有低分/超量 → exit 2
"""
import argparse
import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "docs" / "metrics" / "exec_errors.jsonl"
LOW_SCORE = 60
MONTH_ERROR_LIMIT = 5
SEV_STEP = 10


LEDGER = ROOT / "docs" / "metrics" / "ledger.jsonl"


def derive(month=None, path=None):
    """从 ledger 的 review 判定推导执行层通过率分。

    tasks = 有 review 记录的子单数；first_pass = 首条 review 为 PASS 的子单数；
    score = round(100 * first_pass / tasks)；无数据 → None。
    """
    rows = _load(path or LEDGER)
    by = {}
    for r in rows:
        if r.get("stage") != "review":
            continue
        if month and str(r.get("ts", ""))[:7] != month:
            continue
        tid = r.get("task") or "?"
        by.setdefault(tid, []).append(r.get("verdict"))
    tasks = len(by)
    fp = sum(1 for vs in by.values() if vs and vs[0] == "PASS")
    flags = sum(1 for vs in by.values() for v in vs if v == "FLAG")
    return {"tasks": tasks, "first_pass": fp, "flags": flags,
            "score": round(100 * fp / tasks) if tasks else None}


def live_alert(month=None, path=None, low=LOW_SCORE, flag_limit=3, err_limit=3, err_path=LOG):
    """复核判 FLAG 时当场看：当月通过率分 < low 或 FLAG>=flag_limit 或 手工错误>=err_limit → ⚠。"""
    month = month or dt.date.today().strftime("%Y-%m")
    d = derive(month, path)
    errs = [r for r in _load(err_path) if str(r.get("month") or str(r.get("ts", ""))[:7]) == month]
    if not d["tasks"] and not errs:
        return ""
    if (d["score"] is not None and d["score"] < low) or d["flags"] >= flag_limit or len(errs) >= err_limit:
        return (f"⚠ 执行层本月得分 {d['score']}（首轮通过 {d['first_pass']}/{d['tasks']}，"
                f"FLAG {d['flags']} 次，手工错误 {len(errs)} 次）→ 建议换更高档执行模型")
    return ""


def _load(path=LOG):
    p = Path(path)
    if not p.exists():
        return []
    rows = []
    for line in p.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except ValueError:
            pass
    return rows


def scores(month=None, path=LOG):
    """{model: {"events": n, "score": s}}；month=YYYY-MM 或 None（全部）。"""
    out = {}
    for r in _load(path):
        if month and r.get("month") != month:
            continue
        m = str(r.get("model") or "?")
        d = out.setdefault(m, {"events": 0, "score": 100})
        d["events"] += 1
        try:
            sev = int(r.get("severity", 2))
        except (TypeError, ValueError):
            sev = 2
        d["score"] = max(0, d["score"] - sev * SEV_STEP)
    return out


def alerts(sc, low=LOW_SCORE, limit=MONTH_ERROR_LIMIT):
    """超阈值的 model 列表（错误数 ≥ limit 或 分数 < low）。"""
    return sorted(m for m, d in sc.items() if d["events"] >= limit or d["score"] < low)


def add(model, note, severity=2, task="", month=None, path=LOG):
    now = dt.datetime.now()
    rec = {"ts": now.isoformat(timespec="seconds"), "month": month or now.strftime("%Y-%m"),
           "model": model, "task": task, "severity": int(severity), "note": note}
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    sc = scores(rec["month"], path)
    return rec, sc.get(model), alerts(sc)


def report_lines(month=None, path=LOG, low=LOW_SCORE, limit=MONTH_ERROR_LIMIT):
    sc = scores(month, path)
    if not sc:
        return ["(尚无执行层错误记录)"]
    lines = ["| 模型 | 错误数 | 分数 |", "|---|---|---|"]
    for m in sorted(sc):
        d = sc[m]
        lines.append(f"| {m} | {d['events']} | {d['score']} |")
    bad = alerts(sc, low, limit)
    if bad:
        lines.append("")
        lines.append(f"超阈值（错误数≥{limit} 或 分数<{low}）：{', '.join(bad)}")
    return lines


def main(argv=None):
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--add", action="store_true")
    g.add_argument("--report", action="store_true")
    g.add_argument("--check", action="store_true")
    ap.add_argument("--model", default="")
    ap.add_argument("--note", default="")
    ap.add_argument("--severity", type=int, default=2)
    ap.add_argument("--task", default="")
    ap.add_argument("--month", default="")
    ap.add_argument("--path", default=str(LOG))
    ap.add_argument("--low", type=int, default=LOW_SCORE)
    ap.add_argument("--limit", type=int, default=MONTH_ERROR_LIMIT)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    month = a.month or dt.date.today().strftime("%Y-%m")

    if a.add:
        if not a.model or not a.note:
            print("[exec_score] --add 需要 --model 和 --note")
            return 2
        rec, info, _bad = add(a.model, a.note, a.severity, a.task, month, a.path)
        print(json.dumps(rec, ensure_ascii=False))
        if info and (info["score"] < a.low or info["events"] >= a.limit):
            print(f"⚠ 执行层犯错超阈值：{a.model} 本月 {info['events']} 次 / 分数 {info['score']}（阈值 {a.limit} / {a.low}）")
            print("  → 月度重评时会给出换强模型结论；现在就换请联系主人")
        return 0

    if a.check:
        sc = scores(month, a.path)
        bad = alerts(sc, a.low, a.limit)
        if bad:
            print("⚠ 执行层超阈值:", ", ".join(bad))
            return 2
        print("[exec_score] ok")
        return 0

    sc = scores(month, a.path)
    if a.json:
        print(json.dumps({"month": month, "scores": sc, "alerts": alerts(sc, a.low, a.limit)}, ensure_ascii=False))
    else:
        print("\n".join(report_lines(month, a.path, a.low, a.limit)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
