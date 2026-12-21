# -*- coding: utf-8 -*-
"""tree_hash.py — 冻结 / 核对「工作树指纹」（审的 == 提交的）。

用法：
  python scripts/tree_hash.py --repo <repo> [--write <文件>]
  python scripts/tree_hash.py --repo <repo> --expect <hash>
  python scripts/tree_hash.py --repo <repo> --expect <hash> --head

说明：
  - 默认算 **工作树** 的 tree 哈希（含未跟踪、非忽略文件；用临时 index，不动真 index）
  - --head 算 HEAD^{tree}（提交完核对用）
  - 与 --expect 不一致 → 退出码 1
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


def new_tmpdir(prefix):
    """运行目录 / state 目录下的普通临时目录（继承沙箱授权；不用系统 temp）。"""
    scripts = str(Path(__file__).resolve().parent)
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import sop
    return sop.new_tmpdir(prefix)


def worktree_tree(repo):
    """临时 index 里把工作树写成 tree；返回 hash。"""
    repo = str(Path(repo).resolve())
    td = new_tmpdir("dsh-treeidx")
    env = os.environ.copy()
    env["GIT_INDEX_FILE"] = str(td / "index")
    try:
        for args in (["read-tree", "HEAD"], ["add", "-A"]):
            r = subprocess.run(["git", "-C", repo] + args, env=env,
                               capture_output=True, text=True, encoding="utf-8", errors="replace")
            if r.returncode != 0:
                raise RuntimeError("git %s failed: %s" % (" ".join(args), (r.stderr or "")[:300]))
        r = subprocess.run(["git", "-C", repo, "write-tree"], env=env,
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode != 0:
            raise RuntimeError("git write-tree failed: " + (r.stderr or "")[:300])
        return r.stdout.strip()
    finally:
        shutil.rmtree(td, ignore_errors=True)


def head_tree(repo):
    r = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD^{tree}"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError((r.stderr or "")[:300])
    return r.stdout.strip()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--write", default="", help="把 hash 写到这个文件")
    ap.add_argument("--expect", default="", help="期望的 hash（不一致 exit 1）")
    ap.add_argument("--head", action="store_true", help="用 HEAD^{tree} 而不是工作树")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    h = head_tree(a.repo) if a.head else worktree_tree(a.repo)
    out = {"repo": str(Path(a.repo).resolve()), "kind": "head" if a.head else "worktree", "tree": h}
    if a.write:
        Path(a.write).write_text(h + "\n", encoding="utf-8")
    if a.expect and a.expect.strip() != h:
        out["expect"] = a.expect.strip()
        out["ok"] = False
        print(json.dumps(out, ensure_ascii=False) if a.json else
              "[tree_hash] MISMATCH current=%s expect=%s" % (h[:12], a.expect[:12]))
        return 1
    out["ok"] = True
    print(json.dumps(out, ensure_ascii=False) if a.json else "[tree_hash] %s %s" % (out["kind"], h))
    return 0


if __name__ == "__main__":
    sys.exit(main())
