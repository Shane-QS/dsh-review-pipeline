# -*- coding: utf-8 -*-
"""KIT 模型月度重评。

做三件事（只读，唯一写入是 --write 的报告）：
1. 拉 OpenRouter /api/v1/models 最新价格，和 docs/模型选型.md 行的基线比
2. 检查当前选型模型是否还在、价格变了多少
3. 提示存在人工要看的：benchlm.ai 排名有没有新王
"""
import argparse
import datetime as dt
import json
import sys
import urllib.request
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
OUT_DIR = KIT / "docs" / "model-review"

# 基线：docs/模型选型.md §二（2026-12-15 拉取，$ / 百万 token）
BASELINE = {
    "openai/gpt-6.3-astra": (8.00, 40.00),
    "google/gemini-4-neon": (3.00, 15.00),
    "anthropic/claude-opus-5.5": (4.00, 20.00),
    "openai/gpt-6.1-terra": (1.00, 5.00),
    "anthropic/claude-sonnet-5.5": (2.00, 10.00),
    "anthropic/claude-haiku-5.5": (0.10, 0.50),
    "deepseek/deepseek-v4.1-flash-1214": (0.15, 0.60),
    "openai/gpt-6-luna": (0.10, 0.50),
}

# 当前环节选型（docs/模型选型.md §一）
ROUTES = {
    "任务单起草": "deepseek/deepseek-v4.1-flash-1214",
    "审单判官": "anthropic/claude-sonnet-5.5",
    "复核判官": "anthropic/claude-sonnet-5.5",
    "Round 2 复杂(Neon)": "google/gemini-4-neon",
    "Round 1 执行器": "deepseek/deepseek-v4.1-flash-1214",
    "Round 2 执行器(备)": "openai/gpt-6.1-terra",
    "难任务": "openai/gpt-6.3-astra",
    "多模态代码": "anthropic/claude-opus-5.5",
}


def fetch_models():
    req = urllib.request.Request("https://openrouter.ai/api/v1/models",
                                 headers={"User-Agent": "dsh-kit-model-review"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return {m["id"]: m for m in json.load(r).get("data", [])}


def exec_section(month=None, path=None):
    """月度报告里的「执行层打分」节（不联网）；用 ledger 复核判定推导的通过率分。"""
    import exec_score
    month = month or dt.date.today().strftime("%Y-%m")
    d = exec_score.derive(month, path)
    lines = ["## 执行层打分（ledger 复核推导）", ""]
    if not d["tasks"]:
        lines.append("(本月无复核记录)")
        return lines
    lines.append(f"- 复核子单 {d['tasks']} 个；首轮通过 {d['first_pass']}；FLAG {d['flags']} 次")
    lines.append(f"- 分数 {d['score']}（= 100 × 首轮通过 / 子单数）")
    if d["score"] is not None and d["score"] < exec_score.LOW_SCORE:
        lines += ["", ("**换强模型**：分数 <60 → 把执行器槽位换成更强模型"
                       "（候选 openai/gpt-6.1-terra、openai/gpt-6.3-astra）；"
                       "换模型后需重跑 golden + 回归。")]
    return lines


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true", help="写报告到 docs/model-review/YYYY-MM.md")
    args = ap.parse_args(argv)

    today = dt.date.today()
    try:
        models = fetch_models()
    except Exception as e:
        print("拉取 OpenRouter 失败:", e)
        return 2

    lines = ["# 模型月度重评 %s" % today.strftime("%Y-%m"), "",
             "基线: docs/模型选型.md §二（2026-12-15）", ""]

    print("=== 价格变动（基线 2026-12-15 → 现在）===")
    lines += ["| 模型 | 旧价 in/out | 新价 in/out | 变动 |", "|---|---|---|---|"]
    changed = 0
    for mid, (bi, bo) in BASELINE.items():
        m = models.get(mid)
        if not m:
            print("  [下架] %s" % mid); lines.append("- 下架: %s" % mid); changed += 1; continue
        p = m.get("pricing", {})
        ni, no = float(p.get("prompt", 0)) * 1e6, float(p.get("completion", 0)) * 1e6
        flag = ""
        if abs(ni - bi) / bi > 0.05 or abs(no - bo) / bo > 0.05:
            flag = "  <-- 变动"
            changed += 1
        print("  %-40s %5.2f/%5.2f -> %5.2f/%5.2f%s" % (mid, bi, bo, ni, no, flag))
        lines.append("| %s | %.2f/%.2f | %.2f/%.2f |%s" % (mid, bi, bo, ni, no, " 变动" if flag else ""))

    print("\n=== 当前选型是否仍在 ===")
    missing = 0
    for role, mid in ROUTES.items():
        ok = mid in models
        if not ok: missing += 1
        print("  %-18s %-40s %s" % (role, mid, "OK" if ok else "!! 下架"))
        lines.append("- %s: %s %s" % (role, mid, "OK" if ok else "!! 下架"))

    lines += [""] + exec_section()
    print("\n".join(exec_section()))

    lines += ["", "## 需要人工看的", "",
              "- https://benchlm.ai 排名（脚本抓不稳）：有没有新模型进前 10",
              "- 有变动 → 改 docs/模型选型.md §一/§二，同步 KIT-项目记录.md",
              ""]

    print("\n汇总: 价格变动 %d 条 | 选型下架 %d 条 | 模型总数 %d" % (changed, missing, len(models)))
    print("人工待看: https://benchlm.ai 排名有无新模型进前10")

    if args.write:
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        out = OUT_DIR / ("%s.md" % today.strftime("%Y-%m"))
        out.write_text("\n".join(lines), encoding="utf-8")
        print("已写报告:", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
