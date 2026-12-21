# -*- coding: utf-8 -*-
"""flow_check.py — 收尾前的“流程凭证”审计（治“调度官自己说走完了”）。

v1 用法：
  python scripts/flow_check.py --tid T-20261215-09 [--dir <工件目录>] [--fast] [--json]

v1.5 大任务（父任务）用法：
  python scripts/flow_check.py --tid <父id> --parent [--dir <父目录>] [--json]

工件约定（**放 repo 外**，免得被当成改动）：
  单任务：
    <.dsh-work>/<tid>/01_orig.txt 02_task.md 03_draft.json 04_assert.log 05_review.json
  大任务（--parent）：
    <.dsh-work>/<父id>/
      00_orig.txt          原话
      01_parent.md         父任务单
      03_split.json        plan_check.py 输出（ok=true）
      03_plan_review.json  judge --stage plan 的输出（PASS）
      subtasks/<子id>/     每个 5 件套（01_orig,02_task,03_draft,04_assert,05_review）
      integration/
        04_assert.log      (父任务单跑 assert)
        05_review.json     (集成复核 judge --stage review)

--fast（快车道）：只查 02_task.md + 04_assert.log（VERDICT: PASS）
退出码：0 = 凭证齐 / 1 = 缺东西
"""
import argparse
import contextlib
import hashlib
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKROOT = ROOT / ".dsh-work"


def _read(p):
    try:
        return p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _task_sha(p):
    """任务单 sha，与 judge.inputs_of 的 task_sha 同口径（read_text 归一化换行后的 utf-8）。"""
    try:
        return hashlib.sha256(Path(p).read_text(encoding="utf-8", errors="replace").encode("utf-8")).hexdigest()
    except OSError:
        return ""


def _file_sha(p):
    """原话文件 sha，与 judge.inputs_of 的 orig_sha 同口径（原始字节）。"""
    try:
        return hashlib.sha256(Path(p).read_bytes()).hexdigest()
    except OSError:
        return ""


def _verdict_pass(p):
    try:
        return json.loads(_read(p)).get("verdict") == "PASS"
    except Exception:
        return False


def _assert_pass(t):
    """assert 日志里要有一行精确等于 '[assert] VERDICT: PASS'（PASS_WITH_SKIP 不算）。"""
    return any(line.strip() == "[assert] VERDICT: PASS" for line in t.splitlines())


def _toml(p):
    import tomllib
    t = _read(p)
    m = re.search(r"```toml\s*\n(.*?)```", t, re.DOTALL)
    if not m:
        return {}
    try:
        return tomllib.loads(m.group(1))
    except ValueError:
        return {}


def _stage_ok(p, stage):
    try:
        return json.loads(_read(p)).get("_stage") == stage
    except Exception:
        return False


def _tree_hash(t):
    m = re.search(r"\[assert\] TREE_HASH:\s*([0-9a-f]{40})", t)
    return m.group(1) if m else None


def _out_sha_ok(obj, ledger_path):
    try:
        rows = [json.loads(l) for l in Path(ledger_path).read_text(encoding="utf-8").splitlines() if l.strip()]
    except (OSError, ValueError):
        return False
    sha = hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
    return any(r.get("out_sha") == sha for r in rows)


def check_single(d, fast=False, ledger_path=None):
    """查一个v1单件目录；返回 (ok_list, missing)。"""
    missing, ok_list = [], []

    def need(fn, what):
        p = d / fn
        if not p.exists():
            missing.append("%s（缺 %s）" % (fn, what))
            return None
        return p

    p = need("02_task.md", "任务单")
    tsha = ""
    if p:
        ok_list.append("02_task.md")
        tsha = _task_sha(p)

    if not fast:
        p = need("01_orig.txt", "主人原话")
        orig_sha = ""
        if p:
            ok_list.append("01_orig.txt")
            orig_sha = _file_sha(p)
        for fn, stg in (("03_draft.json", "draft"), ("05_review.json", "review")):
            p = need(fn, "判官输出")
            if not p:
                continue
            obj = None
            try:
                obj = json.loads(_read(p))
            except Exception:
                missing.append("%s 不是合法 JSON" % fn)
                continue
            if obj.get("verdict") != "PASS":
                missing.append("%s 的 verdict=%s（不是 PASS）" % (fn, obj.get("verdict")))
            elif obj.get("_stage") != stg:
                missing.append("%s 的 _stage=%r（应为 %s）" % (fn, obj.get("_stage"), stg))
            else:
                ok_list.append(fn)
            if (obj.get("_inputs") or {}).get("task_sha") != tsha:
                missing.append(f"{fn}._inputs.task_sha 与 02_task 不符/缺失")
            if fn == "03_draft.json" and orig_sha and (obj.get("_inputs") or {}).get("orig_sha") != orig_sha:
                missing.append(f"{fn}._inputs.orig_sha 与 01_orig 不符/缺失")
            if ledger_path and not _out_sha_ok(obj, ledger_path):
                missing.append(f"{fn} 在 ledger 里没有同 out_sha 的记录")

    p = need("04_assert.log", "assert 日志")
    if p:
        t = _read(p)
        if _assert_pass(t):
            ok_list.append("04_assert.log")
        else:
            missing.append("04_assert.log 里没有 '[assert] VERDICT: PASS'")
        if not _tree_hash(t):
            missing.append("04_assert.log 缺 TREE_HASH")
    return ok_list, missing


def check_parent(d, ledger_path=None):
    missing, ok_list = [], []

    def need(rel, what):
        p = d / rel
        if not p.exists():
            missing.append("%s（缺 %s）" % (rel, what))
            return None
        return p

    for rel, what in (("00_orig.txt", "原话"), ("01_parent.md", "父任务单")):
        p = need(rel, what)
        if p:
            ok_list.append(rel)
    parent_sha = _task_sha(d / "01_parent.md")
    parent_orig_sha = _file_sha(d / "00_orig.txt")

    p = need("03_split.json", "拆单机器检查")
    if p:
        try:
            obj = json.loads(_read(p))
            if obj.get("ok") is True:
                ok_list.append("03_split.json")
            else:
                missing.append("03_split.json 的 ok 不是 true")
        except Exception:
            missing.append("03_split.json 不是合法 JSON")

    p = need("03_plan_review.json", "拆单审查")
    if p:
        pobj = None
        with contextlib.suppress(Exception):
            pobj = json.loads(_read(p))
        if _verdict_pass(p):
            if not _stage_ok(p, "plan"):
                missing.append("03_plan_review.json 缺 _stage=plan")
            else:
                ok_list.append("03_plan_review.json")
        else:
            missing.append("03_plan_review.json 的 verdict 不是 PASS")
        if not isinstance(pobj, dict) or (pobj.get("_inputs") or {}).get("task_sha") != parent_sha:
            missing.append("03_plan_review.json._inputs.task_sha 与 01_parent 不符/缺失")
        if parent_orig_sha and (not isinstance(pobj, dict) or (pobj.get("_inputs") or {}).get("orig_sha") != parent_orig_sha):
            missing.append("03_plan_review.json._inputs.orig_sha 与 00_orig 不符/缺失")

    subs_dir = d / "subtasks"
    subs = sorted(x for x in subs_dir.glob("*") if x.is_dir()) if subs_dir.is_dir() else []
    if not subs:
        missing.append("subtasks/ 下没有子任务目录")
    for sd in subs:
        ok2, miss2 = check_single(sd, fast=False, ledger_path=ledger_path)
        if miss2:
            missing += ["subtasks/%s: %s" % (sd.name, m) for m in miss2]
        else:
            ok_list.append("subtasks/%s" % sd.name)

    inter = d / "integration"
    for rel, what, kind in (("04_assert.log", "集成 assert 日志", "assert"),
                            ("05_review.json", "集成复核", "review")):
        p = need("integration/" + rel, what)
        if not p:
            continue
        if kind == "assert":
            _t = _read(p)
            if _assert_pass(_t):
                ok_list.append("integration/" + rel)
            else:
                missing.append("integration/04_assert.log 里没有 '[assert] VERDICT: PASS'")
            if not _tree_hash(_t):
                missing.append("integration/04_assert.log 缺 TREE_HASH")
        else:
            if _verdict_pass(p):
                if not _stage_ok(p, "integration"):
                    missing.append("integration/05_review.json 缺 _stage=integration")
                else:
                    ok_list.append("integration/" + rel)
            else:
                missing.append("integration/05_review.json 的 verdict 不是 PASS")
    want = _toml(d / "01_parent.md").get("required_new_tests") or []
    if want:
        t = _read(d / "integration" / "04_assert.log")
        m = re.search(r"\[assert\] PASSED_TESTS:\s*(.*)", t)
        got = [x.strip() for x in (m.group(1).split(",") if m else []) if x.strip()]
        miss = [w for w in want if w not in got]
        if miss:
            missing.append("integration/04_assert.log 的 PASSED_TESTS 缺: " + ", ".join(miss))
    if not (d / "00_kb.md").exists():
        missing.append("缺 00_kb.md（查库留痕；没查库？）")
    return ok_list, missing


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--tid", required=True)
    ap.add_argument("--dir", default="")
    ap.add_argument("--fast", action="store_true")
    ap.add_argument("--parent", action="store_true", help="大任务（父任务）工件检查")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--repo", default="", help="父任务：用 git 核对 TREE_HASH == HEAD^{tree}")
    ap.add_argument("--ledger", default="")
    a = ap.parse_args(argv)

    d = Path(a.dir) if a.dir else (WORKROOT / a.tid)
    warnings = []
    led = a.ledger or (os.environ.get("DSH_LEDGER") or "").strip() or str(ROOT / "docs" / "metrics" / "ledger.jsonl")
    if a.parent:
        ok_list, missing = check_parent(d, ledger_path=led)
        if a.repo:
            import subprocess
            th = _tree_hash(_read(d / "integration" / "04_assert.log"))
            r = subprocess.run(["git", "-C", a.repo, "rev-parse", "HEAD^{tree}"],
                               capture_output=True, text=True)
            head_tree = (r.stdout or "").strip()
            if th and (r.returncode != 0 or head_tree != th):
                missing.append("TREE_HASH != HEAD^{tree}（审的与提交的不是同一棵树）")
    
    else:
        ok_list, missing = check_single(d, fast=a.fast, ledger_path=led)

    res = {"tid": a.tid, "dir": str(d), "fast": a.fast, "parent": a.parent, "ok": not missing,
           "ok_items": ok_list, "missing": missing, "warnings": warnings}
    if a.json:
        print(json.dumps(res, ensure_ascii=False))
    else:
        print("[flow_check] %s  %s" % (a.tid, "PASS" if not missing else "FAIL"))
        for x in ok_list:
            print("  ok   ", x)
        for x in missing:
            print("  MISS ", x)
        for x in warnings:
            print("  WARN ", x)
    return 0 if not missing else 1


if __name__ == "__main__":
    sys.exit(main())
