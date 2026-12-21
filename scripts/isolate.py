# -*- coding: utf-8 -*-
"""isolate.py — 执行器隔离：在一次性副本里改，改完取 diff 回主仓。

用法：
  python scripts/isolate.py new  --repo <repo> --tid <tid> [--dest <目录>] [--base <ref>]
  python scripts/isolate.py diff --dir <副本> [--out <patch>]
  python scripts/isolate.py apply --repo <repo> --patch <patch>

规则：
  - 副本用 `git clone --no-hardlinks` 建，detach 到基线 commit；**删掉 origin remote**（不能 push）
  - 执行器只许在副本目录里改；改完 `isolate diff` 出 patch → 主仓 `git apply` → 照常 assert/复核
  - 副本默认放 .dsh-work/<tid>/sandbox
"""
import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def sh(args, cwd=None, timeout=300):
    r = subprocess.run(args, cwd=cwd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    return r.returncode, (r.stdout or ""), (r.stderr or "")


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    n = sub.add_parser("new")
    n.add_argument("--repo", required=True)
    n.add_argument("--tid", required=True)
    n.add_argument("--dest", default="")
    n.add_argument("--base", default="")

    d = sub.add_parser("diff")
    d.add_argument("--dir", required=True)
    d.add_argument("--out", default="")

    a = sub.add_parser("apply")
    a.add_argument("--repo", required=True)
    a.add_argument("--patch", required=True)
    a.add_argument("--expect-base", default="")

    x = ap.parse_args(argv)
    if x.cmd == "new":
        repo = Path(x.repo).resolve()
        base = x.base or _state_base(repo, x.tid) or ("dsh/%s-before" % x.tid)
        rc, out, err = sh(["git", "-C", str(repo), "rev-parse", "--verify", base])
        if rc != 0:
            print("[isolate] 基线不存在:", base, (err or "")[:200]); return 1
        base_sha = out.strip()
        dest = Path(x.dest) if x.dest else (ROOT / ".dsh-work" / x.tid / "sandbox")
        if dest.exists():
            print("[isolate] 目标已存在（不覆盖）:", dest); return 1
        dest.parent.mkdir(parents=True, exist_ok=True)
        rc, o, e = sh(["git", "clone", "--quiet", "--no-hardlinks", str(repo), str(dest)], timeout=300)
        if rc != 0:
            print("[isolate] clone 失败:", (e or "")[:300]); return 1
        rc, o, e = sh(["git", "-C", str(dest), "checkout", "--quiet", "--detach", base_sha])
        if rc != 0:
            print("[isolate] checkout 失败:", (e or "")[:300]); return 1
        sh(["git", "-C", str(dest), "remote", "remove", "origin"])
        meta = {"repo": str(repo), "tid": x.tid, "base": base_sha, "created": time.strftime("%Y-%m-%d %H:%M:%S")}
        meta_path = Path(str(dest) + ".isolate.json")
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        print("[isolate] 副本:", dest)
        print("[isolate] base:", base_sha[:12], "（origin 已删，不能 push）")
        print("[isolate] 让执行器只在这个目录里改；改完 isolate diff → git apply 回主仓")
        return 0

    if x.cmd == "diff":
        src = Path(x.dir).resolve()
        meta = {}
        try:
            meta = json.loads(Path(str(src) + ".isolate.json").read_text(encoding="utf-8"))
        except Exception:
            pass
        base = meta.get("base", "HEAD")
        sh(["git", "-C", str(src), "add", "-A"])
        rc, out, err = sh(["git", "-C", str(src), "diff", "--cached", "--binary", base])
        if rc != 0:
            print("[isolate] diff 失败:", (err or "")[:300]); return 1
        outp = Path(x.out) if x.out else (src.parent / "executor.patch")
        outp.write_bytes(out.encode("utf-8"))
        print("[isolate] patch ->", outp, len(out), "chars")
        return 0

    if x.cmd == "apply":
        repo = Path(x.repo).resolve()
        rc, st_out, _ = sh(["git", "-C", str(repo), "status", "--porcelain"])
        if rc != 0 or st_out.strip():
            print("[isolate] 主仓工作区不干净（或被锁），拒绝 apply:", st_out.strip()[:200]); return 1
        if x.expect_base:
            rc, head_out, _ = sh(["git", "-C", str(repo), "rev-parse", "HEAD"])
            if rc != 0 or not head_out.strip().startswith(x.expect_base):
                print("[isolate] HEAD 不是期望的基线:", x.expect_base); return 1
        rc, o, e = sh(["git", "-C", str(repo), "apply", "--whitespace=nowarn", x.patch])
        if rc != 0:
            print("[isolate] apply 失败:", (e or "")[:300]); return 1
        print("[isolate] applied ->", x.repo)
        return 0

    return 1


def _state_base(repo, tid):
    """assert --start 存在 repo 外 state 的基线 head（优先于兼容 tag）；取不到返回 None。"""
    try:
        import sop
        return sop.state_baseline(repo, tid)
    except (ImportError, OSError):
        return None


if __name__ == "__main__":
    sys.exit(main())
