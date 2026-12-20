"""sop.py 的纯函数单测（不联网）。"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import sop


def test_extract_json():
    assert sop.extract_json("junk line\n{\"a\": 1}") == {"a": 1}
    assert sop.extract_json("no json") is None


def test_load_toml(tmp_path):
    p = tmp_path / "t.md"
    p.write_text('# x\n```toml\nid = "T-1"\nallow = ["a.py"]\n```\n', encoding="utf-8")
    assert sop.load_toml(p)["id"] == "T-1"


def test_build_coverage(tmp_path):
    d = tmp_path / "subtasks" / "T-1-01"
    d.mkdir(parents=True)
    (d / "02_task.md").write_text(
        '# c\n```toml\nid = "T-1-01"\ncovers = ["A1"]\nrequired_new_tests = ["tests/t.py::test_a"]\n```\n',
        encoding="utf-8")
    (d / "05_review.json").write_text(json.dumps({"verdict": "PASS"}), encoding="utf-8")
    txt = sop.build_coverage(tmp_path)
    assert "T-1-01" in txt and "A1" in txt and "PASS" in txt


def test_is_pass_exact():
    assert sop.is_pass("[assert] VERDICT: PASS\n")
    assert not sop.is_pass("[assert] VERDICT: PASS_WITH_SKIP\n")