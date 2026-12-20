# -*- coding: utf-8 -*-
"""ask_claude 的确定性单测（0 token、不联网）。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import ask_claude as ac


def test_pick_latest_order():
    ms = [
        {"id": "anthropic/claude-old", "created": 1},
        {"id": "anthropic/claude-new", "created": 3},
        {"id": "anthropic/claude-mid", "created": 2},
    ]
    assert ac.pick_latest(ms)[0] == "anthropic/claude-new"
    assert ac.pick_latest(ms)[-1] == "anthropic/claude-old"


def test_pick_latest_empty():
    assert ac.pick_latest([]) == []
