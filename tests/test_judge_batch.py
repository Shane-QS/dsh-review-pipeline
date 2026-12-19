# -*- coding: utf-8 -*-
"""judge_batch 的确定性单测（0 token）。"""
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
