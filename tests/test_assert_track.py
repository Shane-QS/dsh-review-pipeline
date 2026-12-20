"""assert.load_task 的 track 白名单校验。"""
import importlib
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
A = importlib.import_module("assert")


def test_track_whitelist(tmp_path):
    p = tmp_path / "t.md"
    p.write_text('```toml\nid = "T-1"\ntrack = "standardz"\n```\n', encoding="utf-8")
    with pytest.raises(SystemExit):
        A.load_task(p)

    p.write_text('```toml\nid = "T-1"\ntrack = "fast"\n```\n', encoding="utf-8")
    assert A.load_task(p)["track"] == "fast"
