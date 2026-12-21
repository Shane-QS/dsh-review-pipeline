# -*- coding: utf-8 -*-
"""judge_batch.py — 大 diff 的复核（按文件分批调 judge.py，规则不变：任一批 FLAG 即 FLAG）。

用法：
  python scripts/judge_batch.py --task <任务单.md> --diff <full.diff> --assert-log <assert.log>
                                [--stage {review,integration}] [--context <上下文.md>]
                                [--max-chars 60000] [--model ...]

只在 judge.py 的 --max-chars 超限时用（集成复核的大 diff）。
每批在任务单后追加一段「本批只含这些文件」说明，免得判官因为没看到别的文件
判本阶段对应的枚举（review → MISSING_SPEC；integration → INT_MISSING）。
退出码：0 = 全批 PASS ｜ 3 = 任一批 FLAG ｜ 4 = 任一批 JUDGE_ERROR
"""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path

JUDGE = Path(__file__).with_name("judge.py")
STAGE_MISSING = {"review": "MISSING_SPEC", "integration": "INT_MISSING"}


def new_tmpdir(prefix):
    """运行目录 / state 目录下的普通临时目录（继承沙箱授权；不用系统 temp）。"""
    scripts = str(Path(__file__).resolve().parent)
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import sop
    return sop.new_tmpdir(prefix)


def split_diff(diff):
    """按 `diff --git ` 切块。返回 [(header, text)]。"""
    parts = diff.split("\ndiff --git ")
    blocks = []
    if diff.startswith("diff --git "):
        parts = diff.split("\ndiff --git ")
        parts[0] = parts[0]
    for i, p in enumerate(parts):
        txt = p if i == 0 else "diff --git " + p
        if not txt.strip():
            continue
        first = txt.splitlines()[0]
        # 取 b/ 后面的文件路径
        name = first
        if " b/" in first:
            name = first.split(" b/", 1)[1].strip()
        blocks.append((name, txt))
    return blocks


def batches(blocks, max_chars):
    cur, cur_names, cur_len = [], [], 0
    out = []
    for name, txt in blocks:
        if len(txt) > max_chars:
            raise ValueError("单个文件块超过 max_chars：%s（%d 字符）" % (name, len(txt)))
        if cur_len + len(txt) > max_chars and cur:
            out.append(cur)
            cur, cur_names, cur_len = [], [], 0
        cur.append(txt); cur_names.append(name); cur_len += len(txt)
    if cur:
        out.append(cur)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", required=True)
    ap.add_argument("--diff", required=True)
    ap.add_argument("--assert-log", required=True)
    ap.add_argument("--stage", choices=["review", "integration"], default="review",
                    help="复核阶段：review（默认，子单复核）或 integration（集成复核）")
    ap.add_argument("--context", default="", help="透传给 judge.py 的附加上下文文件")
    ap.add_argument("--max-chars", type=int, default=60000)
    ap.add_argument("--model", default="")
    a = ap.parse_args(argv)

    task_txt = Path(a.task).read_text(encoding="utf-8")
    diff_txt = Path(a.diff).read_text(encoding="utf-8")
    if not diff_txt.strip():
        print("[judge_batch] diff 为空"); return 4

    blocks = split_diff(diff_txt)
    if not blocks:
        print("[judge_batch] diff 切块失败"); return 4
    try:
        bs = batches(blocks, a.max_chars)
    except ValueError as e:
        print("[judge_batch] JUDGE_ERROR:", e); return 4

    print(f"[judge_batch] stage={a.stage} diff {len(diff_txt)} 字符 → {len(bs)} 批")

    codes = []
    missing_code = STAGE_MISSING[a.stage]
    td = new_tmpdir("judge-batch")
    try:
        for i, b in enumerate(bs, 1):
            names = []
            for txt in b:
                names.append(txt.splitlines()[0].split(" b/")[-1].strip())
            bdiff = Path(td) / ("batch-%d.diff" % i)
            bdiff.write_text("\n".join(b) + "\n", encoding="utf-8")
            note = (f"\n\n【本批说明】本批 diff 只包含以下文件：{'、'.join(names)}。\n"
                    f"其他文件由其他批次审。**不得**仅因本批没有某个文件而判 {missing_code}。\n")
            btask = Path(td) / ("task-%d.md" % i)
            btask.write_text(task_txt + note, encoding="utf-8")
            cmd = [sys.executable, str(JUDGE), "--stage", a.stage, "--task", str(btask),
                   "--diff", str(bdiff), "--assert-log", a.assert_log]
            if a.context:
                cmd += ["--context", a.context]
            if a.model:
                cmd += ["--model", a.model]
            print("[judge_batch] batch %d/%d: %s" % (i, len(bs), "、".join(names)))
            r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
            sys.stdout.write(r.stdout)
            if r.stderr:
                sys.stderr.write(r.stderr)
            codes.append(r.returncode)
    finally:
        shutil.rmtree(td, ignore_errors=True)

    if any(c == 4 for c in codes):
        print("[judge_batch] VERDICT: JUDGE_ERROR"); return 4
    if any(c == 3 for c in codes):
        print("[judge_batch] VERDICT: FLAG"); return 3
    if all(c == 0 for c in codes):
        print("[judge_batch] VERDICT: PASS（%d 批全部 PASS）" % len(codes)); return 0
    print("[judge_batch] 未知返回码:", codes); return 4


if __name__ == "__main__":
    sys.exit(main())
