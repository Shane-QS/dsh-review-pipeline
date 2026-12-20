# -*- coding: utf-8 -*-
"""pipeline_health.py — 流水线自己的「确定性体检」（0 token；对应 Anthropic SDLC 的维护 loop）。

读 docs/metrics/ledger.jsonl · rounds.json · docs/golden/latest.json · docs/metrics/kb_log.jsonl，
算指标、对阈值；有异常 → 写一份 intent 草稿到 docs/brain-inbox/<date>-intent-<slug>.md（待主人看）。

用法： python scripts/pipeline_health.py [--json] [--write-intent]
退出码：0 = 无问题 / 1 = 有超阈值的项
"""
import argparse
import datetime as dt
import json
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEDGER = ROOT / "docs" / "metrics" / "ledger.jsonl"
ROUNDS = ROOT / "docs" / "metrics" / "rounds.json"
GOLDEN = ROOT / "docs" / "golden" / "judge-golden.json"
LATEST = ROOT / "docs" / "golden" / "latest.json"
KBLOG = ROOT / "docs" / "metrics" / "kb_log.jsonl"
INBOX = ROOT / "docs" / "brain-inbox"

TH_REDO = 0.20        # 沿用规则 §5.1：>20% 考虑换起草模型
TH_FUSE = 0.30        # rounds>2 的任务占比 >30%
MIN_DRAFT = 20        # §5.1：最小样本 n≥20 才报警
MIN_ROUNDS = 5        # 轮次样本 <5 不报警（旧测试数据会误报）


def _jsonl(p):
    if not p.exists():
        return []
    out = []
    for l in p.read_text(encoding="utf-8", errors="replace").splitlines():
        if l.strip():
            try:
                out.append(json.loads(l))
            except Exception:
                pass
    return out


def compute():
    rows = _jsonl(LEDGER)
    issues = []
    metrics = {}
    total = sum(float(r.get("cost") or 0) for r in rows)
    metrics["calls"] = len(rows)
    metrics["cost_usd"] = round(total, 4)

    bystage = {}
    for r in rows:
        st = r.get("stage") or r.get("kind") or "?"
        bystage.setdefault(st, {"n": 0, "cost": 0.0, "verdicts": {}})
        bystage[st]["n"] += 1
        bystage[st]["cost"] += float(r.get("cost") or 0)
        v = r.get("verdict") or "?"
        bystage[st]["verdicts"][v] = bystage[st]["verdicts"].get(v, 0) + 1
    metrics["by_stage"] = {k: {"n": v["n"], "cost": round(v["cost"], 4), "verdicts": v["verdicts"]}
                           for k, v in bystage.items()}

    draft = [r for r in rows if r.get("stage") == "draft"]
    redo = [r for r in draft if r.get("verdict") == "FLAG"
            and r.get("code") in ("DRAFT_MISSING", "DRAFT_OVERREACH")]
    if draft:
        rate = len(redo) / len(draft)
        metrics["redo_draft_rate"] = round(rate, 3)
        metrics["draft_n"] = len(draft)
        if len(draft) >= MIN_DRAFT and rate > TH_REDO:
            issues.append("REDO_DRAFT %.0f%% > %.0f%%（考虑换起草模型）" % (rate * 100, TH_REDO * 100))
    else:
        metrics["redo_draft_rate"] = None

    # rounds / 熔断
    rounds = {}
    if ROUNDS.exists():
        try:
            rounds = json.loads(ROUNDS.read_text(encoding="utf-8"))
        except Exception:
            rounds = {}
    if isinstance(rounds, dict) and rounds:
        over = [k for k, v in rounds.items()
                if isinstance(v, dict) and (v.get("rounds") or 0) > 2]
        rate = len(over) / len(rounds)
        metrics["rounds_tasks"] = len(rounds)
        metrics["rounds_over2"] = len(over)
        metrics["fuse_rate"] = round(rate, 3)
        if len(rounds) >= MIN_ROUNDS and rate > TH_FUSE:
            issues.append("熔断率 %.0f%% > %.0f%%（rounds>2 的任务 %d/%d）"
                          % (rate * 100, TH_FUSE * 100, len(over), len(rounds)))
    else:
        metrics["fuse_rate"] = None

    # golden 是否新鲜
    if LATEST.exists():
        try:
            d = json.loads(LATEST.read_text(encoding="utf-8"))
            metrics["golden_ok"] = d.get("ok")
            metrics["golden_n"] = d.get("n")
            metrics["golden_k"] = d.get("k")
            metrics["golden_model"] = d.get("model")
            try:
                sys.path.insert(0, str(ROOT / "scripts"))
                import judge
                cur = judge.prompt_sha()
                gcount = len(json.loads(GOLDEN.read_text(encoding="utf-8")))
            except Exception as e:
                cur = None
                gcount = -1
                issues.append(f"golden 新鲜度无法判定（读 judge-rules/题集失败）：{str(e)[:120]}")
            fresh = (d.get("prompt_sha") == cur) and \
                    (d.get("golden_sha") == hashlib.sha256(GOLDEN.read_bytes()).hexdigest()) and \
                    (d.get("ok") == d.get("n")) and (d.get("n") == gcount)
            metrics["golden_fresh"] = bool(fresh)
            if not fresh:
                issues.append("golden 过期：prompt 或题集变了，最新结果不代表当前配置（重跑 judge_golden --k 3）")
        except Exception as e:
            metrics["golden_fresh"] = None
            issues.append(f"读 docs/golden/latest.json 失败：{str(e)[:120]}")
    else:
        issues.append("没有 docs/golden/latest.json（还没跑过 golden）")

    kb = _jsonl(KBLOG)
    metrics["kb_lookups"] = len(kb)

    return metrics, issues


def write_intent(issues):
    INBOX.mkdir(parents=True, exist_ok=True)
    day = dt.date.today().isoformat()
    p = INBOX / ("%s-intent-health.md" % day)
    body = ("---\nfrom: kit\nstatus: pending（intent 草稿，待主人看）\nsource: pipeline_health.py\n---\n\n"
            "# intent 草稿：流水线体检异常（%s）\n\n" % day)
    body += "## 发现\n" + "".join("- %s\n" % x for x in issues)
    body += "\n## 要解决什么\n（待主人补：影响谁 / 边界 / 成功标准 / 约束）\n"
    p.write_text(body, encoding="utf-8")
    return p


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--write-intent", action="store_true")
    a = ap.parse_args(argv)

    metrics, issues = compute()
    if a.json:
        print(json.dumps({"metrics": metrics, "issues": issues}, ensure_ascii=False, indent=1))
    else:
        print("[health] calls=%s  cost=$%s  REDO_DRAFT=%s  fuse_rate=%s  golden_fresh=%s"
              % (metrics.get("calls"), metrics.get("cost_usd"), metrics.get("redo_draft_rate"),
                 metrics.get("fuse_rate"), metrics.get("golden_fresh")))
        for k, v in metrics.get("by_stage", {}).items():
            print("  %-8s n=%-3s cost=$%-9s verdicts=%s" % (k, v["n"], v["cost"], v["verdicts"]))
        for x in issues:
            print("  !!", x)
        if not issues:
            print("  无异常")

    if issues and a.write_intent:
        p = write_intent(issues)
        print("[health] intent 草稿 ->", p)
    return 1 if issues else 0


if __name__ == "__main__":
    sys.exit(main())
