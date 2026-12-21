# -*- coding: utf-8 -*-
"""judge_batch 的确定性单测（0 token）。"""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import judge_batch as jb

DIFF = (
    "diff --git a/a.py b/a.py\n"
    "--- a/a.py\n"
    "+++ b/a.py\n"
    "+print(1)\n"
    "diff --git a/b.py b/b.py\n"
    "--- a/b.py\n"
    "+++ b/b.py\n"
    "+print(2)\n"
)


def test_split_names():
    b = jb.split_diff(DIFF)
    assert [x[0] for x in b] == ["a.py", "b.py"]


def test_batches_split_when_small():
    b = jb.split_diff(DIFF)
    assert [len(x) for x in jb.batches(b, 60)] == [1, 1]


def test_batches_merge_when_big():
    b = jb.split_diff(DIFF)
    assert [len(x) for x in jb.batches(b, 400)] == [2]


def test_single_block_too_big():
    b = jb.split_diff(DIFF)
    try:
        jb.batches(b, 5)
    except ValueError as e:
        assert "max_chars" in str(e)
    else:
        raise AssertionError("expected ValueError")


def test_batch_supports_integration_stage(tmp_path, monkeypatch):
    task = tmp_path / "task.md"
    task.write_text("# 父任务单\n", encoding="utf-8")
    diff = tmp_path / "full.diff"
    diff.write_text(DIFF, encoding="utf-8")
    log = tmp_path / "assert.log"
    log.write_text("[assert] VERDICT: PASS\n", encoding="utf-8")
    ctx = tmp_path / "context.md"
    ctx.write_text("【覆盖表】\n", encoding="utf-8")
    seen = {}

    def fake_run(cmd, **kw):
        seen["cmd"] = list(cmd)
        seen["task"] = Path(cmd[cmd.index("--task") + 1]).read_text(encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(jb.subprocess, "run", fake_run)
    rc = jb.main(["--task", str(task), "--diff", str(diff), "--assert-log", str(log),
                  "--stage", "integration", "--context", str(ctx)])
    assert rc == 0
    cmd = seen["cmd"]
    assert cmd[cmd.index("--stage") + 1] == "integration"
    assert cmd[cmd.index("--context") + 1] == str(ctx)
    assert "INT_MISSING" in seen["task"]
    assert "MISSING_SPEC" not in seen["task"]
