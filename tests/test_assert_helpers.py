# -*- coding: utf-8 -*-
"""assert.py 的确定性单测（不依赖 git 仓库、0 token）。"""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("dsh_assert", ROOT / "scripts" / "assert.py")
a = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(a)


def test_allow_exact():
    assert a.allow_match("calc.py", ["calc.py"])
    assert not a.allow_match("calc2.py", ["calc.py"])


def test_allow_dir():
    assert a.allow_match("src/a/b.py", ["src/"])
    assert not a.allow_match("other/a.py", ["src/"])


def test_allow_glob_case_insensitive():
    assert a.allow_match("tests/test_a.py", ["tests/test_*.py"])
    assert a.allow_match("CALC.PY", ["calc.py"])


def test_parse_pytest_counts():
    d = a.parse_pytest_counts("3 passed, 1 failed, 2 skipped in 1.2s")
    assert d.get("passed") == 3 and d.get("failed") == 1 and d.get("skipped") == 2


def test_has_secret_true():
    assert a.has_secret("token = 'sk-abcdefghijklmnopqrstuvwxyz123456'")
    assert a.has_secret('password = "my_super_secret_value_123"')


def test_has_secret_false():
    assert not a.has_secret("password = os.environ['MY_PASSWORD']")
    assert not a.has_secret("print('hello world')")


def test_load_task_ok(tmp_path):
    p = tmp_path / "t.md"
    p.write_text('# x\n```toml\nid = "T-1"\nallow = ["a.py"]\n```\n', encoding="utf-8")
    d = a.load_task(p)
    assert d["id"] == "T-1" and d["allow"] == ["a.py"]


def test_load_task_bad_allow(tmp_path):
    p = tmp_path / "t.md"
    p.write_text('# x\n```toml\nid = "T-1"\nallow = "a.py"\n```\n', encoding="utf-8")
    try:
        a.load_task(p)
    except SystemExit:
        return
    raise AssertionError("expected SystemExit")


def test_golden_latest_auto_allowed():
    assert a.is_auto_allowed("docs/golden/latest.json")
    assert a.is_auto_allowed("DOCS\\GOLDEN\\LATEST.JSON")
    assert not a.is_auto_allowed("docs/golden/judge-golden.json")
    files = ["scripts/assert.py", "docs/golden/latest.json", "README.md"]
    assert a.out_of_scope_violations(files, ["scripts/assert.py"]) == ["README.md"]
    # 只免越权，不是工具 metrics：仍计入 changed / 提交
    assert not a.is_tool_metric("docs/golden/latest.json")
