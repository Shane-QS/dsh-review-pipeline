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

def test_confirm_file(tmp_path):
    assert not sop.confirm_ok(tmp_path)
    (tmp_path / "01_confirm.txt").write_text("确认\n", encoding="utf-8")
    assert sop.confirm_ok(tmp_path)


def test_tag_exists(tmp_path):
    import subprocess
    r = tmp_path / "r"; r.mkdir()

    def g(*a):
        subprocess.run(["git", "-C", str(r)] + list(a), check=True, capture_output=True)

    g("init", "-q"); g("config", "user.email", "t@e"); g("config", "user.name", "t")
    (r / "a.txt").write_text("x", encoding="utf-8")
    g("add", "-A"); g("commit", "-q", "-m", "init")
    assert not sop.tag_exists(str(r), "T1")
    g("tag", "dsh/T1-before")
    assert sop.tag_exists(str(r), "T1")

def test_child_start_requires_parent_tag(tmp_path):
    import subprocess
    r = tmp_path / "r"; r.mkdir()

    def g(*a):
        subprocess.run(["git", "-C", str(r)] + list(a), check=True, capture_output=True)

    g("init", "-q"); g("config", "user.email", "t@e"); g("config", "user.name", "t")
    (r / "a.txt").write_text("x", encoding="utf-8")
    g("add", "-A"); g("commit", "-q", "-m", "i")
    t = tmp_path / "02_task.md"
    t.write_text('```toml\nid = "C-1"\nparent = "P-1"\n```\n', encoding="utf-8")
    ok, msg = sop.parent_started(str(r), t)
    assert not ok and "父单" in msg
    g("tag", "dsh/P-1-before")
    ok, msg = sop.parent_started(str(r), t)
    assert ok


def test_start_requires_draft_pass(tmp_path):
    p = tmp_path / "03_draft.json"
    p.write_text(json.dumps({"verdict": "FLAG"}), encoding="utf-8")
    assert not sop.is_pass_json(p)
    p.write_text(json.dumps({"verdict": "PASS"}), encoding="utf-8")
    assert sop.is_pass_json(p)


def test_judge_rc_gate():
    assert sop.judge_rc_ok(0) and sop.judge_rc_ok(3)
    assert not sop.judge_rc_ok(4)


def test_preflight_requires_kb(tmp_path):
    assert not sop.kb_ok(tmp_path)
    (tmp_path / "00_kb.md").write_text("kb", encoding="utf-8")
    assert sop.kb_ok(tmp_path)
