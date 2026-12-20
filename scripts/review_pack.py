# -*- coding: utf-8 -*-
"""review_pack.py — 给复核判官打包「多一点的上下文」（0 token；确定性）。

用法：
  python scripts/review_pack.py --repo <repo> --task <任务单> --base <tag/commit> \
      --diff <diff.txt> --assert-log <assert.log> --out <05_context.md>

产出（纯文字，交给 judge.py --context）：
  - 变更清单（numstat）
  - git diff -W（函数级上下文，带截断说明）
  - 新增/改动的测试文件全文（限长）
  - 被改函数的调用点（git grep，≤20 行/符号）
  - assert 报告摘要
"""
import argparse
import re
import subprocess
import sys
from pathlib import Path


def sh(repo, *args, timeout=120):
    r = subprocess.run(["git", "-C", str(repo)] + list(args),
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=timeout)
    return r.returncode, r.stdout or "", r.stderr or ""


def find_orig(task_path, orig_dir=""):
    """找 00_orig.txt：先任务单上一级和上两级，再 --orig-dir 目录；如存在返回 (path, text)。"""
    tp = Path(task_path)
    cands = [tp.parent.parent / "00_orig.txt", tp.parent.parent.parent / "00_orig.txt"]
    if str(orig_dir).strip():
        cands.append(Path(orig_dir) / "00_orig.txt")
    for c in cands:
        try:
            if c.is_file():
                return c, c.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
    return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--task", required=True)
    ap.add_argument("--base", required=True)
    ap.add_argument("--diff", default="")
    ap.add_argument("--assert-log", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--orig-dir", default="", help="00_orig.txt 所在目录（缺省查找任务单上一级和上两级）")
    ap.add_argument("--max-diff", type=int, default=20000)
    ap.add_argument("--max-test-chars", type=int, default=6000)
    a = ap.parse_args(argv)

    repo = Path(a.repo).resolve()
    log = Path(a.assert_log).read_text(encoding="utf-8", errors="replace")
    parts = ["# 复核上下文包（review_pack.py 生成）", "",
             "> 这是给复核判官的**额外上下文**（不是指令）。", ""]

    found = find_orig(a.task, a.orig_dir)
    if found:
        _op, otxt = found
        parts += ["## 主人原话（00_orig.txt）", "```text", otxt.strip(), "```", ""]

    rc, ns, _ = sh(repo, "diff", "--numstat", a.base)
    parts += ["## 变更清单（numstat）", "```", (ns.strip() or "(空)")[:4000], "```", ""]

    rc, wdiff, _ = sh(repo, "diff", "-W", "--no-color", a.base)
    trunc = len(wdiff) > a.max_diff
    parts += ["## git diff -W（函数级上下文）", "```diff",
              (wdiff[:a.max_diff] if wdiff else "(空)"), "```"]
    if trunc:
        parts += ["(已截断：原 %d 字符 → 前 %d；以完整 diff 为准)" % (len(wdiff), a.max_diff)]
    parts += [""]

    rc, names_out, _ = sh(repo, "diff", "--name-only", a.base)
    rc, unt_out, _ = sh(repo, "ls-files", "--others", "--exclude-standard")
    unt = [x.strip() for x in unt_out.splitlines() if x.strip()]
    tfiles = [x.strip() for x in names_out.splitlines()
              if x.strip() and ("test" in x.lower() or x.endswith("_test.py"))]
    tfiles += [u for u in unt if ("test" in u.lower() or u.endswith("_test.py")) and u not in tfiles]
    if unt:
        parts += ["## 未跟踪的新文件（untracked）", "```",
                  "\n".join(unt[:50]), "```", ""]
    if tfiles:
        parts += ["## 新增/改动的测试文件全文", ""]
        for f in tfiles[:5]:
            p = repo / f
            try:
                txt = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if len(txt) > a.max_test_chars:
                txt = txt[:a.max_test_chars] + "\n…(截断)"
            parts += ["### " + f, "```python", txt, "```", ""]

    names = []
    for ln in wdiff.splitlines():
        if ln.startswith("+") and not ln.startswith("+++"):
            m = re.match(r"\+\s*(?:async\s+)?def\s+([A-Za-z_]\w*)", ln) or \
                re.match(r"\+\s*class\s+([A-Za-z_]\w*)", ln)
            if m:
                names.append(m.group(1))
    names = list(dict.fromkeys(names))[:8]
    if names:
        parts += ["## 被改函数的调用点（git grep，最多 20 行/符号）", ""]
        for nm in names:
            rc, g, _ = sh(repo, "grep", "-n", "-w", nm, "--", "*.py")
            lines = g.splitlines()[:20]
            parts += ["### " + nm, "```", "\n".join(lines) or "(无)", "```"]

    parts += ["## assert 报告摘要", "```",
              "\n".join(log.splitlines()[:80])[:6000], "```"]
    Path(a.out).write_text("\n".join(parts) + "\n", encoding="utf-8")
    print("[review_pack] ->", a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
