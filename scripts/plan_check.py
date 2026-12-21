# -*- coding: utf-8 -*-
"""plan_check.py — 大任务拆单的机器检查（0 token）。

用法：
  python scripts/plan_check.py --parent <父任务单.md> --children <子单目录或glob...> [--out <json>]

父任务单 toml:
  id = "T-20261220-01"
  [[acceptance]]
  id = "A1"
  text = "……"
  allow = [...]                 # 父 allow（子单是它的子集）
  required_new_tests = [...]    # 集成测试

子任务单 toml:
  id = "T-20261220-01-01"
  parent = "T-20261220-01"
  covers = ["A1"]
  depends_on = []               # 依赖的子单 id
  allow = [...]
  required_new_tests = [...]

检查（有 problem → 退出码 1）：
  - 父任务单有 acceptance（每条有 id + text），id 唯一
  - 子单 parent == 父 id；子单 id 唯一
  - covers ⊆ 父 acceptance；每条 A 至少被一个子单 covers
  - 子单 allow ⊆ 父 allow
  - depends_on 指向存在的子单，无环（给出拓扑序）
  - 没有依赖关系的两个子单，allow 不得重叠
  - 每个 standard 子单：required_new_tests 非空，或有 no_new_tests_reason
  - 父单 toml 有 claims/deferred 时：docs/metrics/backlog.json 的 OPEN 项
    必须 ⊆ claims ∪ deferred（backlog 条目 [{"id","title","status"}]）

输出：JSON（--out 或 stdout）
"""
import argparse
import fnmatch
import glob
import json
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKLOG = ROOT / "docs" / "metrics" / "backlog.json"


def load_toml(path):
    txt = Path(path).read_text(encoding="utf-8")
    m = re.search(r"```toml\s*\n(.*?)```", txt, re.S)
    if not m:
        raise SystemExit("任务单里没有 ```toml 块: " + str(path))
    return tomllib.loads(m.group(1))


def norm(s):
    return str(s).replace("\\", "/").lower()


def as_list(v):
    """toml 字段兼容：缺省/字符串/数组 → 字符串数组（去空）。"""
    if v is None:
        return []
    if isinstance(v, str):
        return [v.strip()] if v.strip() else []
    if isinstance(v, (list, tuple)):
        return [str(x).strip() for x in v if str(x).strip()]
    return []


def load_backlog(path):
    """读 backlog.json → (OPEN id 列表, 错误信息)。"""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return None, f"backlog 读不到/不是合法 JSON: {e}"
    if not isinstance(data, list):
        return None, "backlog 必须是数组 [{id,title,status}]"
    open_ids = []
    for x in data:
        if not isinstance(x, dict) or not str(x.get("id", "")).strip():
            return None, f"backlog 条目缺 id: {x!r}"
        if str(x.get("status", "")).strip().upper() == "OPEN":
            open_ids.append(str(x["id"]).strip())
    return open_ids, ""


def _glob_suffix(p):
    base = p.rsplit("/", 1)[-1]
    i = max(base.rfind("*"), base.rfind("?"), base.rfind("]"))
    return base if i < 0 else base[i + 1:]


def pat_overlap(p, q):
    p, q = norm(p), norm(q)
    if p == q:
        return True
    if p.endswith("/") and q.startswith(p):
        return True
    if q.endswith("/") and p.startswith(q):
        return True
    if any(ch in p for ch in "*?[") or any(ch in q for ch in "*?["):
        if fnmatch.fnmatch(q, p) or fnmatch.fnmatch(p, q):
            return True
        if p.rsplit("/", 1)[0] == q.rsplit("/", 1)[0]:
            sp, sq = _glob_suffix(p), _glob_suffix(q)
            return not (sp and sq and sp != sq)
    return False


def pat_contained(child_p, parent_allow):
    c = norm(child_p)
    for pp in parent_allow:
        p = norm(pp)
        if c == p:
            return True
        if p.endswith("/") and c.startswith(p):
            return True
        if any(ch in p for ch in "*?[") and fnmatch.fnmatch(c, p):
            return True
    return False


def collect_children(specs):
    files = []
    for item in specs:
        p = Path(item)
        if p.is_dir():
            files += [str(x) for x in sorted(p.glob("*.md"))]
            files += [str(x) for x in sorted(p.glob("*/02_task.md"))]
            continue
        if any(ch in item for ch in "*?["):
            files += sorted(glob.glob(item))
        elif p.exists():
            files.append(str(p))
        else:
            raise SystemExit("子任务单/目录不存在: " + item)
    return sorted(set(files))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--parent", required=True)
    ap.add_argument("--children", nargs="+", required=True, help="子任务单文件 / 目录 / glob")
    ap.add_argument("--backlog", default=str(BACKLOG), help="backlog.json（默认仓库 docs/metrics/backlog.json）")
    ap.add_argument("--out", default="")
    a = ap.parse_args(argv)

    pd = load_toml(a.parent)
    parent_id = str(pd.get("id", "")).strip()
    problems, warnings = [], []

    acc = pd.get("acceptance") or []
    acc_ids = []
    for x in acc:
        if not isinstance(x, dict) or not str(x.get("id", "")).strip():
            problems.append("父 acceptance 条目缺 id: %r" % (x,))
            continue
        acc_ids.append(str(x["id"]).strip())
    if not acc_ids:
        problems.append("父任务单没有 acceptance（A1..An）—— 没法对账")
    if len(acc_ids) != len(set(acc_ids)):
        problems.append("父 acceptance id 有重复")

    pallow = pd.get("allow") or []
    if not pallow:
        problems.append("父任务单没有 allow")
    if not (pd.get("required_new_tests") or []) and not str(pd.get("no_new_tests_reason", "")).strip():
        problems.append("父任务单没有 required_new_tests（集成测试）也没有 no_new_tests_reason —— 集成验证无从证明")

    # backlog：父单声明 claims/deferred 时，OPEN 项必须全部被认领或明确延后
    backlog_open, backlog_unclaimed = [], []
    if ("claims" in pd) or ("deferred" in pd):
        open_ids, berr = load_backlog(a.backlog)
        if berr:
            problems.append(berr)
        else:
            allowed = set(as_list(pd.get("claims"))) | set(as_list(pd.get("deferred")))
            backlog_open = list(open_ids)
            backlog_unclaimed = [i for i in open_ids if i not in allowed]
            if backlog_unclaimed:
                problems.append("backlog OPEN 项未被 claims/deferred 覆盖: " + ", ".join(backlog_unclaimed))

    files = collect_children(a.children)
    parent_res = Path(a.parent).resolve()
    files = [f for f in files if Path(f).resolve() != parent_res]
    if not files:
        problems.append("没有找到任何子任务单")

    kids, by_id = [], {}
    for f in files:
        try:
            d = load_toml(f)
        except Exception as e:
            problems.append("%s 解析失败: %s" % (f, e))
            continue
        cid = str(d.get("id", "")).strip()
        if not cid:
            problems.append("%s 缺 id" % f)
            continue
        if cid in by_id:
            problems.append("子单 id 重复: %s" % cid)
            continue
        by_id[cid] = d
        tr = str(d.get("track", "standard")).lower()
        if tr not in ("fast", "standard"):
            problems.append("%s 的 track=%r 非法（只许 fast|standard）" % (cid, tr))
        _deps = d.get("depends_on")
        if isinstance(_deps, str):
            _deps = [_deps] if _deps.strip() else [""]
        kids.append({"file": f, "id": cid, "parent": d.get("parent"),
                     "covers": list(d.get("covers") or []),
                     "depends_on": list(_deps or []),
                     "allow": list(d.get("allow") or []),
                     "required_new_tests": list(d.get("required_new_tests") or []),
                     "track": tr,
                     "no_new_tests_reason": d.get("no_new_tests_reason", "")})

    for k in kids:
        by_id[k["id"]]["depends_on"] = k["depends_on"]

    covered = set()
    for k in kids:
        if str(k.get("parent", "")).strip() != parent_id:
            problems.append("%s 的 parent=%r ≠ 父 id %r" % (k["id"], k.get("parent"), parent_id))
        for c in k["covers"]:
            if c not in acc_ids:
                problems.append("%s covers 了不存在的验收 %r" % (k["id"], c))
            covered.add(c)
        if not k["covers"]:
            problems.append("%s 没有 covers" % k["id"])
        for ap in k["allow"]:
            if not pat_contained(ap, pallow):
                problems.append("%s 的 allow %r 不在父 allow 里" % (k["id"], ap))
        if k["track"] == "standard" and not k["required_new_tests"] and not str(k.get("no_new_tests_reason", "")).strip():
            problems.append("%s 没有 required_new_tests 也没有 no_new_tests_reason" % k["id"])

    for aid in acc_ids:
        if aid not in covered:
            problems.append("父验收 %s 没被任何子单 covers" % aid)

    # 依赖存在 / 无环 / 拓扑序
    order = []
    state = {}
    def visit(cid):
        st = state.get(cid)
        if st == 1:
            raise ValueError("depends_on 有环: %s" % cid)
        if st == 2:
            return
        state[cid] = 1
        for dep in by_id[cid].get("depends_on") or []:
            if dep not in by_id:
                problems.append("%s 依赖不存在的子单 %r" % (cid, dep))
                continue
            visit(dep)
        state[cid] = 2
        order.append(cid)
    for k in kids:
        try:
            visit(k["id"])
        except ValueError as e:
            problems.append(str(e))

    # 无依赖关系的兄弟 allow 重叠
    def reachable(a, b):
        seen, stack = set(), [a]
        while stack:
            cur = stack.pop()
            if cur == b:
                return True
            if cur in seen:
                continue
            seen.add(cur)
            stack += [d for d in (by_id[cur].get("depends_on") or []) if d in by_id]
        return False
    ids = [k["id"] for k in kids]
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            x, y = ids[i], ids[j]
            if reachable(x, y) or reachable(y, x):
                continue
            for pa in by_id[x].get("allow") or []:
                for pb in by_id[y].get("allow") or []:
                    if pat_overlap(pa, pb):
                        problems.append("兄弟 %s / %s 无依赖却 allow 重叠: %r × %r" % (x, y, pa, pb))

    res = {"ok": not problems, "parent": parent_id,
           "acceptance": [str(x.get("id")) for x in acc if isinstance(x, dict)],
           "children": kids, "order": order,
           "backlog_open": backlog_open, "backlog_unclaimed": backlog_unclaimed,
           "problems": problems, "warnings": warnings}

    js = json.dumps(res, ensure_ascii=False, indent=1)
    if a.out:
        Path(a.out).write_text(js + "\n", encoding="utf-8")
        print("[plan_check] %s -> %s" % ("PASS" if res["ok"] else "FAIL", a.out))
    else:
        print(js)
    for p in problems:
        print("  [problem]", p, file=sys.stderr)
    for w in warnings:
        print("  [warn]", w, file=sys.stderr)
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
