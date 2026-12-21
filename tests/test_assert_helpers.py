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


def test_start_without_git_tag(tmp_path, monkeypatch):
    """--start 不依赖 git tag：tag 写不了也能存 state 基线；
    sop/isolate 读基线时能用 state（tag 仍兼容）。"""
    import json
    import subprocess

    def git_ok(*args):
        r = subprocess.run(["git", "-C", str(repo)] + list(args), check=False, capture_output=True,
                           text=True, encoding="utf-8", errors="replace")
        if r.returncode != 0:
            raise AssertionError(r.stderr)
        return r

    repo = tmp_path / "repo"
    repo.mkdir()
    git_ok("init", "-q")
    git_ok("config", "user.email", "t@example.com")
    git_ok("config", "user.name", "t")
    (repo / "scripts").mkdir()
    (repo / "scripts" / "assert.py").write_text("# base-assert\n", encoding="utf-8")
    (repo / "scripts" / "run_with_guard.py").write_text("# base-guard\n", encoding="utf-8")
    (repo / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    git_ok("add", "-A")
    git_ok("commit", "-q", "-m", "base")
    head = git_ok("rev-parse", "HEAD").stdout.strip()

    tid = "T-NOTAG"
    task = tmp_path / "02_task.md"
    task.write_text(f'# t\n```toml\nid = "{tid}"\nallow = ["calc.py"]\n```\n', encoding="utf-8")
    monkeypatch.setenv("DSH_STATE_DIR", str(tmp_path / "state"))

    real_git = a.git

    def fake_git(repo_arg, *args, **kw):
        if args and args[0] == "tag":
            return 128, "", "simulated: git tag unavailable"
        return real_git(repo_arg, *args, **kw)

    monkeypatch.setattr(a, "git", fake_git)
    assert a.main(["--repo", str(repo), "--task", str(task), "--start"]) == 0

    st = a.state_load(repo, tid)
    assert st and st["head"] == head
    tag = subprocess.run(["git", "-C", str(repo), "rev-parse", "--verify", "--quiet",
                          f"refs/tags/dsh/{tid}-before"], check=False, capture_output=True)
    assert tag.returncode != 0

    if str(ROOT / "scripts") not in sys.path:
        sys.path.insert(0, str(ROOT / "scripts"))
    import sop
    assert sop.tag_exists(str(repo), tid)
    frozen = sop.frozen_gate_scripts(str(repo), tid)
    assert frozen is not None
    assert (frozen / "assert.py").read_text(encoding="utf-8") == "# base-assert\n"

    import isolate as iso
    dest = tmp_path / "sandbox"
    assert iso.main(["new", "--repo", str(repo), "--tid", tid, "--dest", str(dest)]) == 0
    meta = json.loads(Path(str(dest) + ".isolate.json").read_text(encoding="utf-8"))
    assert meta["base"] == head
