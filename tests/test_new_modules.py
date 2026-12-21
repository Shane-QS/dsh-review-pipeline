# -*- coding: utf-8 -*-
"""tree_hash / isolate / review_pack 的确定性单测（临时 git 仓库，0 token）。"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import tree_hash
import isolate as iso
import review_pack as rp


def g(repo, *args, check=True):
    r = subprocess.run(["git", "-C", str(repo)] + list(args), capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    if check and r.returncode != 0:
        raise AssertionError(r.stderr)
    return r


def mk_repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    g(repo, "init", "-q")
    g(repo, "config", "user.email", "t@example.com")
    g(repo, "config", "user.name", "t")
    (repo / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    g(repo, "add", "-A")
    g(repo, "commit", "-q", "-m", "init")
    return repo


def test_tree_hash_changes(tmp_path):
    repo = mk_repo(tmp_path)
    h1 = tree_hash.worktree_tree(repo)
    (repo / "calc.py").write_text("def add(a, b):\n    return a + b + 1\n", encoding="utf-8")
    h2 = tree_hash.worktree_tree(repo)
    assert h1 != h2
    assert tree_hash.head_tree(repo) == h1


def test_tree_hash_expect_file(tmp_path):
    repo = mk_repo(tmp_path)
    h = tree_hash.worktree_tree(repo)
    p = tmp_path / "tree.txt"
    rc = tree_hash.main(["--repo", str(repo), "--write", str(p), "--expect", h])
    assert rc == 0 and p.read_text(encoding="utf-8").strip() == h


def test_isolate_roundtrip(tmp_path):
    repo = mk_repo(tmp_path)
    g(repo, "tag", "dsh/T1-before")
    dest = tmp_path / "sandbox"
    assert iso.main(["new", "--repo", str(repo), "--tid", "T1", "--dest", str(dest)]) == 0
    assert dest.exists()
    remotes = g(dest, "remote").stdout.strip()
    assert remotes == ""
    (dest / "calc.py").write_text("def add(a, b):\n    return a + b\n\ndef sub(a, b):\n    return a - b\n", encoding="utf-8")
    patch = tmp_path / "out.patch"
    assert iso.main(["diff", "--dir", str(dest), "--out", str(patch)]) == 0
    assert "def sub" in patch.read_text(encoding="utf-8")
    assert iso.main(["apply", "--repo", str(repo), "--patch", str(patch)]) == 0
    assert "def sub" in (repo / "calc.py").read_text(encoding="utf-8")


def test_review_pack(tmp_path):
    repo = mk_repo(tmp_path)
    base = g(repo, "rev-parse", "HEAD").stdout.strip()
    (repo / "calc.py").write_text("def add(a, b):\n    return a + b\n\ndef sub(a, b):\n    return a - b\n", encoding="utf-8")
    (repo / "tests").mkdir()
    (repo / "tests" / "test_calc.py").write_text(
        "def test_sub():\n    assert True\n", encoding="utf-8")
    g(repo, "add", "-N", ".")
    d = g(repo, "diff", base).stdout
    log = tmp_path / "assert.log"
    log.write_text("[assert] TREE_HASH: abc\n[assert] VERDICT: PASS\n", encoding="utf-8")
    out = tmp_path / "ctx.md"
    diff_file = tmp_path / "d.diff"
    diff_file.write_text(d, encoding="utf-8")
    rc = rp.main(["--repo", str(repo), "--task", str(diff_file), "--base", base,
                  "--diff", str(diff_file), "--assert-log", str(log), "--out", str(out)])
    assert rc == 0
    txt = out.read_text(encoding="utf-8")
    assert "变更清单" in txt and "def sub" in txt and "test_sub" in txt


def test_review_pack_includes_orig(tmp_path):
    repo = mk_repo(tmp_path)
    work = tmp_path / "W"
    task = work / "subtasks" / "S" / "02_task.md"
    task.parent.mkdir(parents=True)
    task.write_text("子任务", encoding="utf-8")
    orig = "主人原话：复核上下文应包含此内容"
    (work / "00_orig.txt").write_text(orig, encoding="utf-8")
    log = tmp_path / "assert.log"
    log.write_text("PASS\n", encoding="utf-8")
    out = tmp_path / "ctx.md"

    rc = rp.main(["--repo", str(repo), "--task", str(task), "--base", "HEAD",
                  "--assert-log", str(log), "--out", str(out)])
    assert rc == 0
    assert orig in out.read_text(encoding="utf-8")


def test_isolate_patch_excludes_meta(tmp_path):
    repo = mk_repo(tmp_path)
    g(repo, "tag", "dsh/T2-before")
    dest = tmp_path / "sandbox"
    assert iso.main(["new", "--repo", str(repo), "--tid", "T2", "--dest", str(dest)]) == 0
    (dest / "calc.py").write_text(
        "def add(a, b):\n    return a + b\n\ndef sub(a, b):\n    return a - b\n", encoding="utf-8")
    patch = tmp_path / "out.patch"
    assert iso.main(["diff", "--dir", str(dest), "--out", str(patch)]) == 0
    txt = patch.read_text(encoding="utf-8")
    files = [l.split(" b/", 1)[1].strip() for l in txt.splitlines() if l.startswith("diff --git ")]
    assert ".isolate.json" not in txt
    assert files == ["calc.py"]


def test_prompt_sha_requires_rules(tmp_path):
    import judge
    try:
        judge.prompt_sha(tmp_path / "nope.md")
    except RuntimeError as e:
        assert "judge-rules" in str(e) or "读不到" in str(e)
    else:
        raise AssertionError("missing rules must raise")

def test_judge_input_limit(tmp_path):
    import judge
    t = tmp_path / "task.md"
    t.write_text('# t\n```toml\nid = "T"\n```\n', encoding="utf-8")
    o = tmp_path / "orig.txt"
    o.write_text("orig", encoding="utf-8")
    rc = judge.main(["--stage", "draft", "--task", str(t), "--orig", str(o), "--max-input-chars", "10"])
    assert rc == 4

def test_judge_inputs_of(tmp_path):
    from types import SimpleNamespace

    import judge
    o = tmp_path / "orig.txt"
    o.write_text("orig", encoding="utf-8")
    a = SimpleNamespace(model="m", diff=None, assert_log=None, orig=str(o))
    d = judge.inputs_of(a, "task")
    assert d["model"] == "m" and "task_sha" in d and "orig_sha" in d


def test_draft_parent_input():
    import re

    import judge
    no_parent = judge.draft_input("原话片段", "任务单正文")
    assert "【父任务单】" not in no_parent
    assert "【主人原话】" in no_parent and "【任务单】" in no_parent

    user = judge.draft_input("原话片段", "任务单正文", parent="父任务单正文")
    assert "【父任务单】" in user
    m = re.search(r"【父任务单】\n<<<(PARENT-[0-9a-f]{12})>>>\n父任务单正文\n<<<END-\1>>>", user)
    assert m, user
    assert "父任务单正文" in user
    # 原话仍是原样片段，父单块不替换原话块
    assert "原话片段" in user
    assert user.index("【主人原话】") < user.index("【任务单】") < user.index("【父任务单】")


def test_ledger_path_env(tmp_path, monkeypatch):
    import json

    import judge
    import ledger
    import sop

    default = Path(ledger.LEDGER)
    before = default.read_bytes() if default.exists() else b""
    run_ledger = tmp_path / "run" / "ledger.jsonl"
    monkeypatch.setenv("DSH_LEDGER", str(run_ledger))

    ledger.log(kind="judge", stage="draft", task="T-1", cost=0.01)
    judge.ledger_log(kind="judge", stage="review", task="T-1", cost=0.02)
    sop._ledger_log(kind="executor", task="T-1", stage="start")

    rows = [json.loads(l) for l in run_ledger.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert [r["kind"] for r in rows] == ["judge", "judge", "executor"]
    assert [r.get("stage") for r in rows] == ["draft", "review", "start"]
    assert (default.read_bytes() if default.exists() else b"") == before
    assert ledger.ledger_path() == run_ledger

    monkeypatch.delenv("DSH_LEDGER")
    assert ledger.ledger_path() == default


def test_rounds_path_env(tmp_path, monkeypatch):
    import json

    import round_guard

    monkeypatch.delenv("DSH_LEDGER", raising=False)
    default = Path(round_guard.F)
    before = default.read_bytes() if default.exists() else b""
    assert round_guard.rounds_path() == default

    run_ledger = tmp_path / "run" / "ledger.jsonl"
    monkeypatch.setenv("DSH_LEDGER", str(run_ledger))
    want = run_ledger.parent / "rounds.json"
    assert round_guard.rounds_path() == want

    round_guard.save({"T-1": {"rounds": 0}})
    assert json.loads(want.read_text(encoding="utf-8")) == {"T-1": {"rounds": 0}}
    assert round_guard.load() == {"T-1": {"rounds": 0}}
    assert (default.read_bytes() if default.exists() else b"") == before

    monkeypatch.setenv("DSH_LEDGER", "   ")
    assert round_guard.rounds_path() == default
