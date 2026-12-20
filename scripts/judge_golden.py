# -*- coding: utf-8 -*-
"""judge_golden.py — 判官 golden set 校准（跑 docs/golden/judge-golden.json）。

golden set = 一组「标准答案」的考题：已知该 PASS 还是 FLAG（哪类硬伤）。
改 prompt / 换模型后重跑它 → 看判官会不会变傻（误 FLAG / 漏 FLAG）。

--k N：同一题跑 N 次，**N 次全对才算过**（Pass^k，看稳定性）。

用法：python scripts/judge_golden.py [--model ...] [--k 3] [--limit N] [--out <json>]
"""
import argparse
import datetime as dt
import time
import uuid
import json
import sys
import urllib.request
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from judge import SYS_DRAFT, SYS_REVIEW, SYS_PLAN, SYS_INTEGRATION, strip_fence, validate, get_key, prompt_sha as judge_prompt_sha  # noqa: E402

GOLDEN = ROOT / "docs" / "golden" / "judge-golden.json"


def call(case, model, max_tokens=128000, timeout=120):
    NL = chr(10)
    stage = case["stage"]
    if stage == "draft":
        sysmsg = SYS_DRAFT
        m1 = "ORIG-" + uuid.uuid4().hex[:12]
        m2 = "TASK-" + uuid.uuid4().hex[:12]
        user = ("【主人原话】" + NL + "<<<" + m1 + ">>>" + NL + case.get("orig", "") + NL + "<<<END-" + m1 + ">>>" + NL + NL
                + "【任务单】" + NL + "<<<" + m2 + ">>>" + NL + case.get("task", "") + NL + "<<<END-" + m2 + ">>>")
        if case.get("rules"):
            m3 = "RULES-" + uuid.uuid4().hex[:12]
            user += (NL + NL + "【硬规则清单】" + NL + "<<<" + m3 + ">>>" + NL
                     + case.get("rules", "") + NL + "<<<END-" + m3 + ">>>")
    elif stage == "review":
        sysmsg = SYS_REVIEW
        m1 = "DIFF-" + uuid.uuid4().hex[:12]
        m2 = "LOG-" + uuid.uuid4().hex[:12]
        user = ("【定稿任务单】" + NL + case.get("task", "") + NL + NL + "【git diff】" + NL + "<<<" + m1 + ">>>" + NL
                + case.get("diff", "") + NL + "<<<END-" + m1 + ">>>" + NL + NL + "【assert 报告】" + NL + "<<<" + m2 + ">>>" + NL
                + case.get("assert_log", "") + NL + "<<<END-" + m2 + ">>>")
    elif stage == "integration":
        sysmsg = SYS_INTEGRATION
        m1 = "IDIFF-" + uuid.uuid4().hex[:12]
        m2 = "ILOG-" + uuid.uuid4().hex[:12]
        user = ("【父任务单】" + NL + case.get("task", "") + NL + NL + "【合并 diff】" + NL + "<<<" + m1 + ">>>" + NL
                + case.get("diff", "") + NL + "<<<END-" + m1 + ">>>" + NL + NL + "【集成 assert 报告】" + NL + "<<<" + m2 + ">>>" + NL
                + case.get("assert_log", "") + NL + "<<<END-" + m2 + ">>>")
        if case.get("context"):
            m3 = "ICTX-" + uuid.uuid4().hex[:12]
            user += (NL + NL + "【覆盖表 / 交接摘要】" + NL + "<<<" + m3 + ">>>" + NL
                     + case.get("context", "") + NL + "<<<END-" + m3 + ">>>")
    else:
        sysmsg = SYS_PLAN
        m1 = "PARENT-" + uuid.uuid4().hex[:12]
        parts = ["【父任务单】", "<<<" + m1 + ">>>", case.get("task", ""), "<<<END-" + m1 + ">>>"]
        for i, ch in enumerate(case.get("children", [])):
            m2 = "CHILD-" + uuid.uuid4().hex[:12]
            parts += ["", "【子任务单 %d】" % (i + 1), "<<<" + m2 + ">>>", ch, "<<<END-" + m2 + ">>>"]
        user = NL.join(parts)
    body = {"model": model, "max_tokens": max_tokens, "system": sysmsg,
            "messages": [{"role": "user", "content": user}]}
    req = urllib.request.Request("https://openrouter.ai/api/v1/messages",
        data=json.dumps(body).encode("utf-8"),
        headers={"Authorization": "Bearer " + get_key(), "Content-Type": "application/json",
                 "anthropic-version": "2023-06-01"})
    for _try in range(4):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                d = json.load(r)
            break
        except urllib.error.HTTPError as e:
            if e.code == 429 and _try < 3:
                time.sleep(15 * (_try + 1))     # 限流：退避重试
                continue
            if 500 <= e.code < 600 and _try < 3:
                time.sleep(5 * (_try + 1))
                continue
            raise
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
            if _try < 3:
                time.sleep(5 * (_try + 1))
                continue
            raise
    txt = "".join(c.get("text", "") for c in d.get("content", []) if c.get("type") == "text")
    if not strip_fence(txt).strip():
        for _try in range(3):
            time.sleep(2)
            try:
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    d = json.load(r)
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
                continue
            txt = "".join(c.get("text", "") for c in d.get("content", []) if c.get("type") == "text")
            if strip_fence(txt).strip():
                break
    if not strip_fence(txt).strip():
        print("[golden] empty text: stop=%r types=%r usage=%r" % (
            d.get("stop_reason"), [c.get("type") for c in d.get("content", [])], d.get("usage")), file=sys.stderr)
    obj = json.loads(strip_fence(txt))
    err = validate(obj, stage)
    return obj, err, d.get("usage", {})

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="anthropic/claude-sonnet-5.5")
    ap.add_argument("--k", type=int, default=1)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out", default="")
    a = ap.parse_args(argv)

    cases = json.loads(GOLDEN.read_text(encoding="utf-8"))
    if a.limit:
        cases = cases[:a.limit]

    results = []
    n_ok = 0
    cost = 0.0
    for c in cases:
        runs_ok = 0
        gots = []
        last = None
        for _i in range(a.k):
            try:
                obj, err, u = call(c, a.model)
            except Exception as e:
                print("%-4s ERR  %s: %s" % (c["id"], type(e).__name__, str(e)[:120]))
                gots.append("ERR")
                continue
            v = obj.get("verdict")
            code = obj.get("code")
            got_codes = obj.get("codes") or ([code] if code else [])
            exp_codes = c.get("expected_codes") or ([c.get("expected_code")] if c.get("expected_code") else [])
            ok = (err is None and v == c["expected"] and
                  (c["expected"] == "PASS" or
                   (code == c.get("expected_code") and set(exp_codes) <= set(got_codes))))
            if ok:
                runs_ok += 1
            cost += float(u.get("cost") or 0)
            gots.append(v)
            last = obj
        ok = (runs_ok == a.k)
        if ok:
            n_ok += 1
        print("%-4s %-4s %d/%d  %-10s 期望 %-4s %-16s"
              % (c["id"], "OK" if ok else "XX", runs_ok, a.k, "/".join(gots),
                 c["expected"], c.get("expected_code") or "-"))
        results.append({"id": c["id"], "ok": ok, "runs_ok": runs_ok, "k": a.k, "gots": gots,
                        "expected": c["expected"], "expected_code": c.get("expected_code"),
                        "reason": (last or {}).get("reason", ""), "advice": (last or {}).get("advice", [])})

    print("\n结果: %d/%d 对（每题 %d 次全对才算） ｜ 花费 $%.4f ｜ model=%s"
          % (n_ok, len(cases), a.k, cost, a.model))
    fp = [r["id"] for r in results if r.get("expected") == "PASS" and "FLAG" in r.get("gots", [])]
    fn = [r["id"] for r in results if r.get("expected") == "FLAG" and "PASS" in r.get("gots", [])]
    print("误 FLAG(该PASS判FLAG): %s ｜ 漏 FLAG(该FLAG判PASS): %s" % (fp or "无", fn or "无"))

    import hashlib
    prompt_sha = judge_prompt_sha()
    golden_sha = hashlib.sha256(GOLDEN.read_bytes()).hexdigest()
    payload = {"model": a.model, "date": dt.date.today().isoformat(), "k": a.k,
               "n": len(cases), "ok": n_ok, "cost": round(cost, 4),
               "prompt_sha": prompt_sha, "golden_sha": golden_sha,
               "false_flag": fp, "missed_flag": fn, "results": results}
    out = a.out or str(ROOT / "docs" / "golden" / ("result-%s.json" % dt.date.today().isoformat()))
    Path(out).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    if (not a.limit) and n_ok == len(cases):
        (ROOT / "docs" / "golden" / "latest.json").write_text(
            json.dumps({k: v for k, v in payload.items() if k != "results"}, ensure_ascii=False, indent=2),
            encoding="utf-8")
    else:
        print("[golden] 未全过或 --limit 部分跑 → 不更新 latest.json")
    print("写到:", out)
    return 0 if n_ok == len(cases) else 1


if __name__ == "__main__":
    sys.exit(main())
