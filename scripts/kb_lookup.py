# -*- coding: utf-8 -*-
"""kb_lookup.py — 调度官写单/拆单前的「查库」工具（0 判官输入）。

用法：
  python scripts/kb_lookup.py --query "拆单 验收 覆盖" --query "回归 断言 金标" \
      --out .dsh-work/<tid>/00_kb.md [--top 3] [--note 关键词] [--rerank]

两条通道：
  1) FTS：调 D:/DSH-Kit/src/pb/search_cli.py（只索引 notes/prefs/facts）；一律 --json --no-log
  2) 直读 grep：lessons.md / taste.md / conflicts.md / docs/方法论索引.md / 知识库可借鉴清单.md
     （这些不在 FTS 里 —— 最该给流水线看的治理层）

不阻断：查不到 / 报错 → 记 miss，退出 0。
产物：--out 的 markdown + docs/metrics/kb_log.jsonl（一行）
规则：KB 只做线索；采纳后必须写成任务单里的条款；**不能**当判官 FLAG 的证据。
"""
import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
from pathlib import Path

KIT = Path("D:/DSH-Kit")
SEARCH_PY = Path("D:/python-envs/pb-bge/Scripts/python.exe")
SEARCH_CLI = KIT / "src" / "pb" / "search_cli.py"
GOV_FILES = [
    KIT / "knowledge" / "lessons.md",
    KIT / "knowledge" / "taste.md",
    KIT / "knowledge" / "conflicts.md",
    KIT / "docs" / "方法论索引.md",
    KIT / "docs" / "知识库可借鉴清单.md",
]
LOG = Path(__file__).resolve().parent.parent / "docs" / "metrics" / "kb_log.jsonl"
MAX_TERMS = 4


def _extract_json(s):
    """search_cli --json 的 stdout 里找 JSON（前面可能带 jieba 的日志）。"""
    i = s.find("{")
    if i < 0:
        return None
    try:
        obj, _ = json.JSONDecoder().raw_decode(s[i:])
        return obj
    except Exception:
        return None


def _render_hits(data):
    hits = data.get("hits") or []
    out = []
    for h in hits:
        out.append("### %s. %s  `%s`  (score %s)" % (h.get("rank"), h.get("title"),
                                                     h.get("path"), h.get("score")))
        t = (h.get("text") or "").strip()
        if t:
            out.append(t)
        if h.get("source"):
            out.append("- 来源：%s" % h.get("source"))
        out.append("")
    return "\n".join(out).strip()


def run_fts(query, top, note, rerank):
    """调 PB 检索：一律 --json --no-log（PB 2026-12-20 加的；不再往 src/pb/out 写日志）。"""
    if not (SEARCH_PY.exists() and SEARCH_CLI.exists()):
        return {"ok": False, "reason": "search_cli 不存在", "out": "", "hits": 0}
    cmd = [str(SEARCH_PY), "-X", "utf8", str(SEARCH_CLI), query, "--top", str(top),
           "--json", "--no-log"]
    if note:
        cmd += ["--note", note]
    if rerank:
        cmd += ["--rerank"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=180)
    except Exception as e:
        return {"ok": False, "reason": "调用失败: %s" % e, "out": "", "hits": 0}
    data = _extract_json(r.stdout or "")
    if data is None:
        return {"ok": False, "reason": "输出不是 JSON", "out": (r.stdout or "")[:2000], "hits": 0}
    hits = data.get("hits") or []
    if data.get("miss") or not hits:
        return {"ok": False, "reason": "未命中", "out": "", "hits": 0}
    return {"ok": True, "reason": "", "out": _render_hits(data), "hits": len(hits)}


def grep_gov(query):
    terms = [t for t in re.split(r"\s+", query.strip()) if t][:MAX_TERMS]
    hits = []
    for f in GOV_FILES:
        if not f.exists():
            continue
        try:
            lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for i, ln in enumerate(lines):
            low = ln.lower()
            if any(t.lower() in low for t in terms):
                hits.append((f, i + 1, ln.strip()[:300]))
    return hits


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--query", action="append", required=True, help="可多次；2~4 个具体名词，不要长句")
    ap.add_argument("--top", type=int, default=3)
    ap.add_argument("--note", default="")
    ap.add_argument("--rerank", action="store_true", help="慢（20-33s），默认不开")
    ap.add_argument("--out", default="")
    a = ap.parse_args(argv)

    today = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    parts = ["# 知识库查痕（%s）" % today, "",
             "> 规则：KB 只做线索。采纳后必须写成任务单里的条款；不能当判官 FLAG 证据。", ""]
    summary = {"queries": a.query, "fts": [], "grep": 0}
    for q in a.query:
        r = run_fts(q, a.top, a.note, a.rerank)
        summary["fts"].append({"q": q, "ok": r["ok"]})
        parts.append("## FTS：%s" % q)
        parts.append("")
        if r["ok"]:
            parts.append("```text")
            parts.append(r["out"].strip()[:8000])
            parts.append("```")
        else:
            parts.append("- （%s）" % (r["reason"] or "未命中"))
        parts.append("")
        gh = grep_gov(q)
        summary["grep"] += len(gh)
        parts.append("### 治理层直读 grep：%s" % q)
        for f, n, text in gh[:20]:
            parts.append("- `%s:%d` %s" % (f, n, text))
        if not gh:
            parts.append("- （无）")
        parts.append("")

    md = "\n".join(parts) + "\n"
    if a.out:
        p = Path(a.out)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(md, encoding="utf-8")
        print("[kb_lookup] ->", p)
    else:
        print(md)

    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"time": today, "queries": a.query,
                                 "fts_ok": sum(1 for x in summary["fts"] if x["ok"]),
                                 "grep_hits": summary["grep"]}, ensure_ascii=False) + "\n")
    except OSError:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
