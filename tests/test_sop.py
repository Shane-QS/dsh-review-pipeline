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
    import hashlib
    (tmp_path / "01_parent.md").write_text("p", encoding="utf-8")
    (tmp_path / "01_confirm.txt").write_text(
        json.dumps({"text": "ok", "parent_sha": hashlib.sha256(b"p").hexdigest()}), encoding="utf-8")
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


def test_orig_subcommand_writes_orig(tmp_path):
    W = tmp_path / "W"
    W.mkdir()
    log = tmp_path / "session.v4.jsonl"
    events = [
        {"type": "user/message", "data": {"message": {"source": {"kind": "user"}, "content": "FIRST"}}},
        {"type": "user/message", "data": {"message": {"source": {"kind": "system"}, "content": "IGNORED"}}},
        {"type": "user/message", "data": {"message": {
            "source": {"kind": "user"},
            "content": [{"type": "text", "text": "把 orig 接进流程"}],
        }}},
    ]
    log.write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in events) + "\n", encoding="utf-8")
    assert sop.main(["orig", "--workdir", str(W), "--session-file", str(log)]) == 0
    assert (W / "00_orig.txt").read_text(encoding="utf-8") == "把 orig 接进流程"
    # --out 覆盖默认路径
    custom = tmp_path / "custom.txt"
    assert sop.main(["orig", "--workdir", str(W), "--out", str(custom),
                     "--session-file", str(log)]) == 0
    assert custom.read_text(encoding="utf-8") == "把 orig 接进流程"
    # 失败非 0
    assert sop.main(["orig", "--workdir", str(W),
                     "--session-file", str(tmp_path / "missing.jsonl")]) != 0


def test_commit_tree_hash_before_commit(tmp_path):
    import subprocess
    import sys
    from pathlib import Path as _P
    r = tmp_path / "r"; r.mkdir()

    def g(*a):
        subprocess.run(["git", "-C", str(r)] + list(a), check=True, capture_output=True)

    g("init", "-q"); g("config", "user.email", "t@e"); g("config", "user.name", "t")
    (r / "a.txt").write_text("x", encoding="utf-8")
    g("add", "-A"); g("commit", "-q", "-m", "i")
    sys.path.insert(0, str(_P(__file__).resolve().parent.parent / "scripts"))
    import tree_hash
    h = tree_hash.worktree_tree(r)
    log = f"[assert] TREE_HASH: {h}\n"
    assert sop.tree_matches(str(r), log)
    (r / "a.txt").write_text("y", encoding="utf-8")
    assert not sop.tree_matches(str(r), log)


def test_commit_prepare_apply(tmp_path):
    """prepare 只写运行目录提交清单（不写仓库）；apply 只 git add/commit（不写运行目录）；默认 = 两步都做。"""
    import subprocess

    import tree_hash
    r = tmp_path / "r"; r.mkdir()

    def g(*a):
        return subprocess.run(["git", "-C", str(r)] + list(a), check=True, capture_output=True,
                              text=True).stdout

    g("init", "-q"); g("config", "user.email", "t@e"); g("config", "user.name", "t")
    (r / "a.py").write_text("x = 1\n", encoding="utf-8")
    g("add", "-A"); g("commit", "-q", "-m", "init")
    g("tag", "dsh/C-1-before")
    base = g("rev-parse", "HEAD").strip()

    W, D = _gate_fixture(tmp_path)
    (D / "05_review.json").write_text(json.dumps({"verdict": "PASS"}), encoding="utf-8")
    sop.state_add(W, "gate", "C-1", sop.file_sha(D / "02_task.md"))
    (r / "a.py").write_text("x = 2\n", encoding="utf-8")
    h1 = tree_hash.worktree_tree(r)
    (D / "04_assert.log").write_text(
        f"[assert] TREE_HASH: {h1}\n[assert] VERDICT: PASS\nchanged : a.py\n", encoding="utf-8")

    # apply 缺清单 → 拒绝
    assert sop.main(["commit", "--apply", "--repo", str(r), "--child-dir", str(D)]) == 1

    # prepare：写运行目录的提交清单，仓库不动（仍停在 base、a.py 未 add/commit）
    assert sop.main(["commit", "--prepare", "--repo", str(r), "--child-dir", str(D),
                     "--message", "msg-1"]) == 0
    man = json.loads((D / "06_commit.json").read_text(encoding="utf-8"))
    assert man["tid"] == "C-1" and man["files"] == ["a.py"]
    assert man["tree_hash"] == h1 and man["message"] == "msg-1"
    assert g("rev-parse", "HEAD").strip() == base
    assert "a.py" in g("status", "--porcelain")
    assert not sop.state_has(W, "commit", "C-1", sop.file_sha(D / "02_task.md"))

    def snapshot():
        out = {}
        for root in (D, W / ".sop"):
            for p in sorted(root.rglob("*")):
                if p.is_file():
                    out[str(p.relative_to(tmp_path))] = p.read_bytes()
        return out

    # apply：只 git add/commit，运行目录一个字节都不动
    before = snapshot()
    assert sop.main(["commit", "--apply", "--repo", str(r), "--child-dir", str(D)]) == 0
    assert snapshot() == before
    assert g("rev-parse", "HEAD^{tree}").strip() == h1
    assert g("log", "-1", "--format=%s").strip() == "msg-1"
    assert not sop.state_has(W, "commit", "C-1", sop.file_sha(D / "02_task.md"))

    # 默认行为兼容旧 commit：prepare + apply + state 记 commit
    (r / "a.py").write_text("x = 3\n", encoding="utf-8")
    h2 = tree_hash.worktree_tree(r)
    (D / "04_assert.log").write_text(
        f"[assert] TREE_HASH: {h2}\n[assert] VERDICT: PASS\nchanged : a.py\n", encoding="utf-8")
    assert sop.main(["commit", "--repo", str(r), "--child-dir", str(D)]) == 0
    assert g("rev-parse", "HEAD^{tree}").strip() == h2
    assert g("log", "-1", "--format=%s").strip() == "C-1"
    assert json.loads((D / "06_commit.json").read_text(encoding="utf-8"))["message"] == "C-1"
    assert sop.state_has(W, "commit", "C-1", sop.file_sha(D / "02_task.md"))


def test_confirm_binds_parent_sha(tmp_path):
    import hashlib
    (tmp_path / "01_parent.md").write_text("p1", encoding="utf-8")
    (tmp_path / "01_confirm.txt").write_text(json.dumps({"text": "ok", "parent_sha": "bad"}), encoding="utf-8")
    assert not sop.confirm_ok(tmp_path)
    (tmp_path / "01_confirm.txt").write_text(
        json.dumps({"text": "ok", "parent_sha": hashlib.sha256(b"p1").hexdigest()}), encoding="utf-8")
    assert sop.confirm_ok(tmp_path)
    (tmp_path / "01_parent.md").write_text("p2", encoding="utf-8")
    assert not sop.confirm_ok(tmp_path)


def test_state_machine_requires_prev(tmp_path):
    sha = "a" * 64
    assert not sop.state_has(tmp_path, "start", "T-1", sha)
    sop.state_add(tmp_path, "start", "T-1", sha)
    assert sop.state_has(tmp_path, "start", "T-1", sha)
    assert not sop.state_has(tmp_path, "start", "T-1", "b" * 64)


def test_judge_json_uses_out_file(tmp_path, monkeypatch):
    def fake_sh(args, cwd=None):
        i = args.index("--out")
        Path(args[i + 1]).write_text(json.dumps({"verdict": "PASS"}), encoding="utf-8")
        return 0, "noise-not-json", ""

    monkeypatch.setattr(sop, "sh", fake_sh)
    rc, obj = sop.judge_json(["--stage", "draft"], tmp_path / "o.json")
    assert rc == 0 and obj and obj["verdict"] == "PASS"


def test_gate_flag_bumps(monkeypatch):
    seen = []

    def fake_sh(args, cwd=None):
        seen.append(args)
        return 0, "", ""

    monkeypatch.setattr(sop, "sh", fake_sh)
    sop.bump_on_flag("T-1")
    assert any("--bump" in a for a in seen)


def test_gate_assert_fail_bumps(tmp_path, monkeypatch, capsys):
    from types import SimpleNamespace
    W = tmp_path / "W"
    D = W / "subtasks" / "C-1"
    D.mkdir(parents=True)
    (W / "01_parent.md").write_text("p", encoding="utf-8")
    (W / "01_confirm.txt").write_text(
        json.dumps({"text": "ok", "parent_sha": sop.file_sha(W / "01_parent.md")}),
        encoding="utf-8")
    (W / "03_plan_review.json").write_text(
        json.dumps({"verdict": "PASS", "_stage": "plan",
                    "_inputs": {"task_sha": sop.task_sha(W / "01_parent.md")}}),
        encoding="utf-8")
    (D / "02_task.md").write_text(
        '# c\n```toml\nid = "C-1"\nallow = ["a.py"]\n```\n', encoding="utf-8")
    (D / "03_draft.json").write_text(
        json.dumps({"verdict": "PASS", "_inputs": {"task_sha": sop.task_sha(D / "02_task.md")}}),
        encoding="utf-8")
    sop.state_add(W, "start", "C-1", sop.file_sha(D / "02_task.md"))
    monkeypatch.setattr(sop, "tag_exists", lambda repo, tid: True)
    frozen = tmp_path / "frozen"; frozen.mkdir()
    (frozen / "assert.py").write_text("", encoding="utf-8")
    (frozen / "run_with_guard.py").write_text("", encoding="utf-8")
    monkeypatch.setattr(sop, "frozen_gate_scripts", lambda repo, tid: frozen)
    seen = []

    def fake_sh(args, cwd=None):
        seen.append([str(x) for x in args])
        if any("assert.py" in x for x in args):
            return 1, "[assert] VERDICT: FAIL\n", ""
        if any("round_guard.py" in x for x in args):
            return 0, "[guard] C-1 rounds=1", ""
        return 0, "", ""

    monkeypatch.setattr(sop, "sh", fake_sh)
    args = SimpleNamespace(repo=str(tmp_path / "r"), child_dir=str(D))
    assert sop.cmd_gate(args) == 1
    guard = [a for a in seen if any("round_guard.py" in x for x in a)]
    assert guard and "--bump" in guard[0] and "C-1" in guard[0]
    assert "进入 Round2" in capsys.readouterr().out
    rows = [json.loads(l) for l in (W / ".sop" / "state.jsonl").read_text(
        encoding="utf-8").splitlines() if l.strip()]
    rounds = [r for r in rows if r.get("cmd") == "round"]
    assert rounds and rounds[-1]["tid"] == "C-1" and rounds[-1]["reason"] == "assert_fail"
    assert rounds[-1]["round"] == 1


def test_gate_cleans_metrics_before_assert(tmp_path, monkeypatch):
    import subprocess
    from types import SimpleNamespace

    r = tmp_path / "r"; r.mkdir()

    def g(*a):
        subprocess.run(["git", "-C", str(r)] + list(a), check=True, capture_output=True)

    g("init", "-q"); g("config", "user.email", "t@e"); g("config", "user.name", "t")
    met = r / "docs" / "metrics"; met.mkdir(parents=True)
    names = ("ledger.jsonl", "rounds.json", "kb_log.jsonl")
    for n in names:
        (met / n).write_text("clean\n", encoding="utf-8")
    (r / "a.py").write_text("x = 1\n", encoding="utf-8")
    g("add", "-A"); g("commit", "-q", "-m", "init")
    for n in names:
        (met / n).write_text("dirty\n", encoding="utf-8")
    (r / "a.py").write_text("y = 2\n", encoding="utf-8")

    W = tmp_path / "W"
    D = W / "subtasks" / "C-1"
    D.mkdir(parents=True)
    (W / "01_parent.md").write_text("p", encoding="utf-8")
    (W / "01_confirm.txt").write_text(
        json.dumps({"text": "ok", "parent_sha": sop.file_sha(W / "01_parent.md")}),
        encoding="utf-8")
    (W / "03_plan_review.json").write_text(
        json.dumps({"verdict": "PASS", "_stage": "plan",
                    "_inputs": {"task_sha": sop.task_sha(W / "01_parent.md")}}),
        encoding="utf-8")
    (D / "02_task.md").write_text(
        '# c\n```toml\nid = "C-1"\nallow = ["a.py"]\n```\n', encoding="utf-8")
    (D / "03_draft.json").write_text(
        json.dumps({"verdict": "PASS", "_inputs": {"task_sha": sop.task_sha(D / "02_task.md")}}),
        encoding="utf-8")
    sop.state_add(W, "start", "C-1", sop.file_sha(D / "02_task.md"))
    monkeypatch.setattr(sop, "tag_exists", lambda repo, tid: True)
    frozen = tmp_path / "frozen"; frozen.mkdir()
    (frozen / "assert.py").write_text("", encoding="utf-8")
    (frozen / "run_with_guard.py").write_text("", encoding="utf-8")
    monkeypatch.setattr(sop, "frozen_gate_scripts", lambda repo, tid: frozen)

    real_sh = sop.sh
    seen = []

    def fake_sh(args, cwd=None):
        args = [str(x) for x in args]
        seen.append(args)
        if any("assert.py" in x for x in args):
            # 跑 assert 的那一刻，三张 metrics 必须已经还原
            assert all((met / n).read_text(encoding="utf-8") == "clean\n" for n in names)
            return 1, "[assert] VERDICT: FAIL\n", ""
        if any("round_guard.py" in x for x in args):
            return 0, "[guard] C-1 rounds=1", ""
        if args and args[0] == "git":
            return real_sh(args, cwd=cwd)
        return 0, "", ""

    monkeypatch.setattr(sop, "sh", fake_sh)
    args = SimpleNamespace(repo=str(r), child_dir=str(D))
    assert sop.cmd_gate(args) == 1

    for n in names:
        assert (met / n).read_text(encoding="utf-8") == "clean\n"
    checkouts = [i for i, a in enumerate(seen) if a[:2] == ["git", "-C"] and "checkout" in a]
    assert len(checkouts) >= 3
    assert any("assert.py" in x for i, a in enumerate(seen) if i > max(checkouts) for x in a)
    # 别的文件不动
    assert (r / "a.py").read_text(encoding="utf-8") == "y = 2\n"


def test_state_file_legacy_fallback(tmp_path, monkeypatch):
    import hashlib
    import importlib.util
    spec = importlib.util.spec_from_file_location("dsh_assert_legacy", ROOT / "scripts" / "assert.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    repo = tmp_path / "repo"
    repo.mkdir()
    monkeypatch.setenv("DSH_STATE_DIR", str(tmp_path / "newstate"))
    h = hashlib.sha1(str(repo.resolve()).encode("utf-8")).hexdigest()[:8]
    legacy = repo / "_probe" / "assert_state" / (repo.name + "-" + h) / "T-1.json"
    legacy.parent.mkdir(parents=True)
    legacy.write_text(json.dumps({"task": "T-1", "head": "base123"}), encoding="utf-8")
    assert mod.state_file(repo, "T-1") == legacy
    assert mod.state_load(repo, "T-1")["head"] == "base123"
    new = mod.state_root() / (repo.name + "-" + h) / "T-1.json"
    new.parent.mkdir(parents=True)
    new.write_text(json.dumps({"task": "T-1", "head": "new456"}), encoding="utf-8")
    assert mod.state_file(repo, "T-1") == new
    assert mod.state_load(repo, "T-1")["head"] == "new456"


def test_integrate_context_includes_orig(tmp_path):
    (tmp_path / "00_orig.txt").write_text("ORIG-RAW-TEXT-9", encoding="utf-8")
    (tmp_path / "00_kb.md").write_text("KB-CONTENT-1", encoding="utf-8")
    (tmp_path / "subtasks").mkdir()
    ctx = sop.build_integration_context(tmp_path)
    assert "ORIG-RAW-TEXT-9" in ctx
    assert "KB-CONTENT-1" in ctx


def test_confirm_requires_tty(tmp_path, monkeypatch):
    import hashlib
    from types import SimpleNamespace
    (tmp_path / "01_parent.md").write_text("p", encoding="utf-8")
    args = SimpleNamespace(workdir=str(tmp_path), text="ok", challenge="")
    monkeypatch.setattr(sop, "_isatty", lambda: False)
    assert sop.cmd_confirm(args) == 1
    monkeypatch.setattr(sop, "_isatty", lambda: True)
    assert sop.cmd_confirm(args) == 1
    args.challenge = hashlib.sha256(b"p").hexdigest()[:6]
    assert sop.cmd_confirm(args) == 0


def test_start_begins_round_guard(tmp_path, monkeypatch):
    import hashlib
    from types import SimpleNamespace

    import ledger
    W = tmp_path / "W"
    D = W / "subtasks" / "C-1"
    D.mkdir(parents=True)
    (W / "01_parent.md").write_text("p", encoding="utf-8")
    (W / "01_confirm.txt").write_text(
        json.dumps({"text": "ok", "parent_sha": hashlib.sha256(b"p").hexdigest()}),
        encoding="utf-8")
    (W / "03_plan_review.json").write_text(
        json.dumps({"verdict": "PASS", "_stage": "plan",
                    "_inputs": {"task_sha": sop.task_sha(W / "01_parent.md")}}),
        encoding="utf-8")
    (D / "02_task.md").write_text(
        '# c\n```toml\nid = "C-1"\nallow = ["a.py"]\n```\n', encoding="utf-8")
    (D / "03_draft.json").write_text(
        json.dumps({"verdict": "PASS", "_inputs": {"task_sha": sop.task_sha(D / "02_task.md")}}),
        encoding="utf-8")
    led = tmp_path / "ledger.jsonl"
    monkeypatch.setattr(ledger, "LEDGER", led)
    monkeypatch.setenv("DSH_EXECUTOR_MODEL", "deepseek/test-executor")
    seen = []

    def fake_sh(args, cwd=None):
        seen.append([str(x) for x in args])
        return 0, "[assert] VERDICT: PASS", ""

    monkeypatch.setattr(sop, "sh", fake_sh)
    args = SimpleNamespace(repo=str(tmp_path / "r"), child_dir=str(D))
    assert sop.cmd_start(args) == 0
    guard = [a for a in seen if any("round_guard.py" in x for x in a)]
    assert guard and "--begin" in guard[0] and "C-1" in guard[0]
    rows = [json.loads(l) for l in led.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert rows and rows[-1]["kind"] == "executor"
    assert rows[-1]["model"] == "deepseek/test-executor"
    assert rows[-1]["task"] == "C-1" and rows[-1]["stage"] == "start"
    assert sop.state_has(W, "start", "C-1", sop.file_sha(D / "02_task.md"))
    monkeypatch.delenv("DSH_EXECUTOR_MODEL", raising=False)
    assert sop.executor_model() == sop.EXECUTOR_MODEL_DEFAULT


def test_integrate_context_includes_deliverables(tmp_path):
    (tmp_path / "00_kb.md").write_text("KB-CONTENT-1", encoding="utf-8")
    (tmp_path / "sched_errors.md").write_text("SCHED-ERRORS-2", encoding="utf-8")
    (tmp_path / "01_parent.md").write_text("PARENT-ONLY-3", encoding="utf-8")
    d = tmp_path / "subtasks" / "C-1"
    d.mkdir(parents=True)
    (d / "02_task.md").write_text(
        '# c\n```toml\nid = "C-1"\ncovers = ["A1"]\n```\n', encoding="utf-8")
    ctx = sop.build_integration_context(tmp_path)
    assert "KB-CONTENT-1" in ctx and "SCHED-ERRORS-2" in ctx
    assert "PARENT-ONLY-3" not in ctx
    assert "C-1" in ctx and "A1" in ctx


def test_child_draft_passes_parent_and_rules(tmp_path, monkeypatch):
    from types import SimpleNamespace
    W = tmp_path / "W"
    D = W / "subtasks" / "C-1"
    D.mkdir(parents=True)
    parent = W / "01_parent.md"
    parent.write_text("parent", encoding="utf-8")
    (D / "01_orig.txt").write_text("orig", encoding="utf-8")
    (D / "02_task.md").write_text("task", encoding="utf-8")
    seen = []

    def fake_judge_json(args, out_path):
        seen.append([str(x) for x in args])
        return 0, {"verdict": "PASS"}

    monkeypatch.setattr(sop, "judge_json", fake_judge_json)
    args = SimpleNamespace(workdir=str(W), child="C-1", repo="")
    assert sop.cmd_child_draft(args) == 0
    assert seen, "judge_json should have been called"
    argv = seen[0]
    assert "--parent" in argv
    assert argv[argv.index("--parent") + 1] == str(parent.resolve())
    assert "--rules" in argv
    assert argv[argv.index("--rules") + 1] == str((ROOT / "docs" / "judge-rules.md").resolve())


def test_plan_passes_orig(tmp_path, monkeypatch):
    from types import SimpleNamespace
    W = tmp_path / "W"
    W.mkdir()
    (W / "01_parent.md").write_text("parent", encoding="utf-8")
    orig = W / "00_orig.txt"
    orig.write_text("orig", encoding="utf-8")
    seen = []

    def fake_judge_json(args, out_path):
        seen.append([str(x) for x in args])
        return 0, {"verdict": "PASS"}

    monkeypatch.setattr(sop, "judge_json", fake_judge_json)
    args = SimpleNamespace(workdir=str(W), repo="")
    assert sop.cmd_plan(args) == 0
    assert len(seen) == 2
    plan_args = seen[1]
    assert plan_args[:2] == ["--stage", "plan"]
    assert "--orig" in plan_args
    assert plan_args[plan_args.index("--orig") + 1] == str(orig.resolve())


def test_relock_syncs_state(tmp_path, monkeypatch):
    import hashlib
    import importlib.util
    spec = importlib.util.spec_from_file_location("dsh_assert_relock", ROOT / "scripts" / "assert.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setenv("DSH_STATE_DIR", str(tmp_path / "state"))
    repo = tmp_path / "repo"
    repo.mkdir()
    W = tmp_path / "W"
    D = W / "subtasks" / "C-1"
    D.mkdir(parents=True)
    task = D / "02_task.md"
    task.write_text('# c\n```toml\nid = "C-1"\nallow = ["a.py"]\n```\n', encoding="utf-8")
    sf = mod.state_file(repo, "C-1")
    sf.parent.mkdir(parents=True, exist_ok=True)
    sf.write_text(json.dumps({"task": "C-1", "head": "base123", "task_sha": "old"}), encoding="utf-8")
    sha = hashlib.sha256(task.read_bytes()).hexdigest()
    assert mod.main(["--repo", str(repo), "--task", str(task), "--relock"]) == 0
    assert json.loads(sf.read_text(encoding="utf-8"))["task_sha"] == sha
    rows = [json.loads(l) for l in (W / ".sop" / "state.jsonl").read_text(
        encoding="utf-8").splitlines() if l.strip()]
    rec = rows[-1]
    assert rec["cmd"] == "start" and rec["tid"] == "C-1"
    assert rec["task_sha"] == sha and rec["relock"] is True and rec["ok"] is True
    assert sop.state_has(W, "start", "C-1", sha)
    # 父单：W = task 上一级
    W2 = tmp_path / "W2"
    W2.mkdir()
    ptask = W2 / "01_parent.md"
    ptask.write_text('# p\n```toml\nid = "P-1"\nallow = ["a.py"]\n```\n', encoding="utf-8")
    sf2 = mod.state_file(repo, "P-1")
    sf2.parent.mkdir(parents=True, exist_ok=True)
    sf2.write_text(json.dumps({"task": "P-1", "head": "base123"}), encoding="utf-8")
    psha = hashlib.sha256(ptask.read_bytes()).hexdigest()
    assert mod.main(["--repo", str(repo), "--task", str(ptask), "--relock"]) == 0
    assert sop.state_has(W2, "start", "P-1", psha)


def test_stale_draft_rejected_after_relock(tmp_path, monkeypatch, capsys):
    """relock（02_task.md sha 变）后，旧 03_draft.json 在 start/gate/commit 被拒并提示重跑 child-draft；
    父单 relock 后旧 03_plan_review.json 在 gate/commit/integrate 被拒并提示重跑 sop plan。"""
    from types import SimpleNamespace

    W = tmp_path / "W"
    D = W / "subtasks" / "C-1"
    D.mkdir(parents=True)
    parent = W / "01_parent.md"
    parent.write_text("p", encoding="utf-8")
    (W / "01_confirm.txt").write_text(
        json.dumps({"text": "ok", "parent_sha": sop.file_sha(parent)}), encoding="utf-8")
    (W / "03_plan_review.json").write_text(
        json.dumps({"verdict": "PASS", "_stage": "plan",
                    "_inputs": {"task_sha": sop.task_sha(parent)}}), encoding="utf-8")
    task = D / "02_task.md"
    task.write_text('# c\n```toml\nid = "C-1"\nallow = ["a.py"]\n```\n', encoding="utf-8")
    draft = D / "03_draft.json"
    old_sha = sop.task_sha(task)
    draft.write_text(json.dumps({"verdict": "PASS", "_inputs": {"task_sha": old_sha}}), encoding="utf-8")
    (D / "05_review.json").write_text(json.dumps({"verdict": "PASS"}), encoding="utf-8")
    sop.state_add(W, "start", "C-1", sop.file_sha(task))
    monkeypatch.setattr(sop, "tag_exists", lambda repo, tid: True)
    calls = []

    def fake_sh(args, cwd=None):
        calls.append([str(x) for x in args])
        return 0, "", ""

    monkeypatch.setattr(sop, "sh", fake_sh)
    args = SimpleNamespace(repo=str(tmp_path / "r"), child_dir=str(D))

    # relock：子单改了 → 旧 draft 的 task_sha 过时
    task.write_text('# c\n```toml\nid = "C-1"\nallow = ["a.py"]\n# relocked\n```\n', encoding="utf-8")
    assert sop.task_sha(task) != old_sha
    for fn in (sop.cmd_start, sop.cmd_gate, sop.cmd_commit):
        assert fn(args) == 1
        assert "child-draft" in capsys.readouterr().out
    assert not any("assert.py" in x for c in calls for x in c)

    # 重跑 child-draft 后 draft 恢复有效；再改父单 → 旧 plan_review 作废
    draft.write_text(json.dumps({"verdict": "PASS", "_inputs": {"task_sha": sop.task_sha(task)}}),
                     encoding="utf-8")
    parent.write_text("p2", encoding="utf-8")
    (W / "01_confirm.txt").write_text(
        json.dumps({"text": "ok", "parent_sha": sop.file_sha(parent)}), encoding="utf-8")
    assert sop.cmd_gate(args) == 1
    assert "sop plan" in capsys.readouterr().out
    assert sop.cmd_commit(args) == 1
    assert "sop plan" in capsys.readouterr().out
    assert sop.cmd_integrate(SimpleNamespace(repo=str(tmp_path / "r"), workdir=str(W))) == 1
    assert "sop plan" in capsys.readouterr().out
    assert not any("assert.py" in x for c in calls for x in c)


def _gate_fixture(tmp_path):
    """门禁前状态齐备的 W/subtasks/C-1（confirm/plan_review/draft/start 都在）。"""
    W = tmp_path / "W"
    D = W / "subtasks" / "C-1"
    D.mkdir(parents=True)
    (W / "01_parent.md").write_text("p", encoding="utf-8")
    (W / "01_confirm.txt").write_text(
        json.dumps({"text": "ok", "parent_sha": sop.file_sha(W / "01_parent.md")}),
        encoding="utf-8")
    (W / "03_plan_review.json").write_text(
        json.dumps({"verdict": "PASS", "_stage": "plan",
                    "_inputs": {"task_sha": sop.task_sha(W / "01_parent.md")}}),
        encoding="utf-8")
    (D / "02_task.md").write_text(
        '# c\n```toml\nid = "C-1"\nallow = ["a.py"]\n```\n', encoding="utf-8")
    (D / "03_draft.json").write_text(
        json.dumps({"verdict": "PASS", "_inputs": {"task_sha": sop.task_sha(D / "02_task.md")}}),
        encoding="utf-8")
    sop.state_add(W, "start", "C-1", sop.file_sha(D / "02_task.md"))
    return W, D


def test_gate_runs_frozen_scripts(tmp_path, monkeypatch):
    """F6：assert 跑基线 tag 里 scripts/*.py 的冻结副本，工作树被改不影响门禁。"""
    import subprocess
    from types import SimpleNamespace

    r = tmp_path / "r"; r.mkdir()

    def g(*a):
        subprocess.run(["git", "-C", str(r)] + list(a), check=True, capture_output=True)

    g("init", "-q"); g("config", "user.email", "t@e"); g("config", "user.name", "t")
    (r / "scripts").mkdir()
    (r / "scripts" / "assert.py").write_text("# frozen-assert-v1\n", encoding="utf-8")
    (r / "scripts" / "chain.py").write_text("# frozen-helper-v1\n", encoding="utf-8")
    (r / "scripts" / "run_with_guard.py").write_text("# frozen-guard-v1\n", encoding="utf-8")
    (r / "a.py").write_text("x = 1\n", encoding="utf-8")
    g("add", "-A"); g("commit", "-q", "-m", "base")
    g("tag", "dsh/C-1-before")
    (r / "scripts" / "assert.py").write_text("# tampered-in-worktree\n", encoding="utf-8")

    _W, D = _gate_fixture(tmp_path)
    real_sh = sop.sh
    seen = []

    def fake_sh(args, cwd=None):
        args = [str(x) for x in args]
        seen.append(args)
        if args and args[0] == "git":
            return real_sh(args, cwd=cwd)
        if any("assert.py" in x for x in args):
            ap = next(Path(x) for x in args if x.endswith("assert.py"))
            assert ap.read_text(encoding="utf-8") == "# frozen-assert-v1\n"
            assert (ap.parent / "chain.py").read_text(encoding="utf-8") == "# frozen-helper-v1\n"
            assert (ap.parent / "run_with_guard.py").read_text(encoding="utf-8") == "# frozen-guard-v1\n"
            assert ap.parent != r / "scripts"
            Path(args[args.index("--log") + 1]).write_text(
                "[assert] VERDICT: FAIL\n", encoding="utf-8")
            return 1, "", ""
        if any("round_guard.py" in x for x in args):
            return 0, "[guard] C-1 rounds=1", ""
        return 0, "", ""

    monkeypatch.setattr(sop, "sh", fake_sh)
    assert sop.cmd_gate(SimpleNamespace(repo=str(r), child_dir=str(D))) == 1
    assert any(any("assert.py" in x for x in a) for a in seen)


def test_gate_runs_assert_under_guard(tmp_path, monkeypatch):
    """F7：gate 的 assert 调用走 run_with_guard.py（--log + 无进展/硬超时参数）。"""
    from types import SimpleNamespace

    _W, D = _gate_fixture(tmp_path)
    frozen = tmp_path / "frozen"; frozen.mkdir()
    (frozen / "assert.py").write_text("# assert\n", encoding="utf-8")
    (frozen / "run_with_guard.py").write_text("# guard\n", encoding="utf-8")
    monkeypatch.setattr(sop, "frozen_gate_scripts", lambda repo, tid: frozen)
    monkeypatch.setattr(sop, "tag_exists", lambda repo, tid: True)
    seen = []

    def fake_sh(args, cwd=None):
        args = [str(x) for x in args]
        seen.append(args)
        if any("assert.py" in x for x in args):
            Path(args[args.index("--log") + 1]).write_text(
                "[assert] VERDICT: FAIL\n", encoding="utf-8")
            return 1, "", ""
        if any("round_guard.py" in x for x in args):
            return 0, "[guard] C-1 rounds=1", ""
        return 0, "", ""

    monkeypatch.setattr(sop, "sh", fake_sh)
    assert sop.cmd_gate(SimpleNamespace(repo=str(tmp_path / "r"), child_dir=str(D))) == 1
    call = next(a for a in seen if any("assert.py" in x for x in a))
    guard = [x for x in call if x.endswith("run_with_guard.py")]
    assert guard and Path(guard[0]) == frozen / "run_with_guard.py"
    assert "--no-progress" in call and "--hard" in call
    assert call[call.index("--log") + 1] == str(D / "04_assert.log")
    after = call[call.index("--") + 1:]
    assert after[0] == sys.executable
    assert any(x.endswith("assert.py") for x in after)


def _sop_next_fixture(tmp_path):
    W = tmp_path / "W"
    D = W / "subtasks" / "C-1"
    D.mkdir(parents=True)
    (W / "00_orig.txt").write_text("原话", encoding="utf-8")
    (W / "00_kb.md").write_text("kb", encoding="utf-8")
    parent = W / "01_parent.md"
    parent.write_text('# p\n```toml\nid = "P-1"\n```\n', encoding="utf-8")
    (W / "03_parent_draft.json").write_text(json.dumps({"verdict": "PASS"}), encoding="utf-8")
    (W / "03_plan_review.json").write_text(
        json.dumps({"verdict": "PASS", "_stage": "plan",
                    "_inputs": {"task_sha": sop.task_sha(parent)}}), encoding="utf-8")
    (W / "01_confirm.txt").write_text(
        json.dumps({"text": "ok", "parent_sha": sop.file_sha(parent)}), encoding="utf-8")
    (D / "01_orig.txt").write_text("原话", encoding="utf-8")
    task = D / "02_task.md"
    task.write_text(
        '# c\n```toml\nid = "C-1"\nparent = "P-1"\nallow = ["a.py", "b.py"]\n```\n',
        encoding="utf-8")
    (D / "03_draft.json").write_text(
        json.dumps({"verdict": "PASS", "_inputs": {"task_sha": sop.task_sha(task)}}),
        encoding="utf-8")
    return W, D, parent, task


def test_next_ready_exec_prompt(tmp_path, capsys):
    W, D, parent, task = _sop_next_fixture(tmp_path)
    assert sop.next_action(W)["action"] == "start"

    # ready：没 start 非 0；补 start 后 0
    assert sop.main(["ready", "--workdir", str(W), "--child-dir", str(D)]) != 0
    assert "start" in capsys.readouterr().out
    sop.state_add(W, "start", "C-1", sop.file_sha(task))
    assert sop.main(["ready", "--workdir", str(W), "--child", "C-1"]) == 0
    assert "READY" in capsys.readouterr().out

    # 缺确认 → next 指回 confirm
    cw = W / "01_confirm.txt"
    conf = cw.read_text(encoding="utf-8")
    cw.unlink()
    assert sop.next_action(W)["action"] == "confirm"
    cw.write_text(conf, encoding="utf-8")

    # exec-prompt：固定提示含任务单绝对路径 / 按单做 / 不 commit / 回调度 / allow
    assert sop.main(["exec-prompt", "--workdir", str(W), "--child", "C-1"]) == 0
    prompt = capsys.readouterr().out
    assert str((D / "02_task.md").resolve()) in prompt
    assert "按任务单做" in prompt and "不 git commit" in prompt
    assert "cross_session_reply" in prompt and "a.py" in prompt
    outp = tmp_path / "prompt.txt"
    assert sop.main(["exec-prompt", "--workdir", str(W), "--child-dir", str(D),
                     "--out", str(outp)]) == 0
    assert "cross_session_reply" in outp.read_text(encoding="utf-8")
    capsys.readouterr()

    # start 后下一步是 exec-prompt（机器输出 JSON）
    assert sop.main(["next", "--workdir", str(W)]) == 0
    act = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert act["action"] == "exec-prompt" and "exec-prompt" in act["command"]

    # 任务单改了 → draft 过期，ready 非 0 并提示 child-draft
    task.write_text(task.read_text(encoding="utf-8") + "# changed\n", encoding="utf-8")
    assert sop.main(["ready", "--workdir", str(W), "--child-dir", str(D)]) != 0
    assert "child-draft" in capsys.readouterr().out
    (D / "03_draft.json").write_text(
        json.dumps({"verdict": "PASS", "_inputs": {"task_sha": sop.task_sha(task)}}),
        encoding="utf-8")
    sop.state_add(W, "start", "C-1", sop.file_sha(task))
    assert sop.main(["ready", "--workdir", str(W), "--child-dir", str(D)]) == 0
    capsys.readouterr()

    # gate PASS → commit → integrate → done
    sop.state_add(W, "gate", "C-1", sop.file_sha(task))
    (D / "05_review.json").write_text(json.dumps({"verdict": "PASS"}), encoding="utf-8")
    assert sop.next_action(W)["action"] == "commit"
    sop.state_add(W, "commit", "C-1", sop.file_sha(task))
    assert sop.next_action(W)["action"] == "integrate"
    sop.state_add(W, "integrate", "P-1", sop.file_sha(parent))
    assert sop.next_action(W)["action"] == "done"


def test_next_env_prefix(tmp_path, monkeypatch, capsys):
    """next/exec-prompt 的命令带当前 DSH_STATE_DIR/DSH_LEDGER 前缀；提交步给出 prepare(调度)→apply(执行器)。"""
    W, D, _parent, task = _sop_next_fixture(tmp_path)
    monkeypatch.delenv("DSH_STATE_DIR", raising=False)
    monkeypatch.delenv("DSH_LEDGER", raising=False)

    # 没设 env → 不带前缀
    act = sop.next_action(W)
    assert act["action"] == "start"
    assert act["command"].startswith("python scripts/sop.py start ")
    assert "$env:" not in act["command"]

    state = str(tmp_path / "state")
    ledger = str(tmp_path / "run" / "ledger.jsonl")
    monkeypatch.setenv("DSH_STATE_DIR", state)
    monkeypatch.setenv("DSH_LEDGER", ledger)
    pref = f"$env:DSH_STATE_DIR='{state}'; $env:DSH_LEDGER='{ledger}'; "

    # next 的 JSON command 自带两段前缀
    assert sop.main(["next", "--workdir", str(W)]) == 0
    out = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert out["command"].startswith(pref + "python scripts/sop.py start ")

    # 只设一个 → 只带那一个
    monkeypatch.delenv("DSH_STATE_DIR")
    act = sop.next_action(W)
    assert act["command"].startswith(
        f"$env:DSH_LEDGER='{ledger}'; python scripts/sop.py start ")
    assert "DSH_STATE_DIR" not in act["command"]
    monkeypatch.setenv("DSH_STATE_DIR", state)

    # exec-prompt 的验证命令同样带前缀
    prompt = sop.build_exec_prompt(W, D)
    assert f"{pref}python -X utf8 -m pytest tests -q" in prompt

    # 推进到提交步：prepare（调度）→ apply（执行器）
    sop.state_add(W, "start", "C-1", sop.file_sha(task))
    assert sop.next_action(W)["action"] == "exec-prompt"
    sop.state_add(W, "gate", "C-1", sop.file_sha(task))
    (D / "05_review.json").write_text(json.dumps({"verdict": "PASS"}), encoding="utf-8")
    act = sop.next_action(W)
    assert act["action"] == "commit"
    steps = act["steps"]
    assert [s["role"] for s in steps] == ["调度", "执行器"]
    assert "--prepare" in steps[0]["command"] and "--apply" in steps[1]["command"]
    assert all(s["command"].startswith(pref) for s in steps)
    assert act["command"] == steps[0]["command"]
    assert "prepare" in act["reason"] and "apply" in act["reason"]


def _paper_fixture(tmp_path):
    W = tmp_path / "W"
    D = W / "subtasks" / "C-1"
    D.mkdir(parents=True)
    (W / "01_orig.txt").write_text("你先把你修好", encoding="utf-8")
    (W / "01_parent.md").write_text(
        '# 父任务单 P-1\n\n## 原话（逐字）\n> 你先把你修好\n\n'
        '```toml\nid = "P-1"\nallow = ["scripts/a.py", "tests/test_a.py"]\n'
        'required_new_tests = ["tests/test_a.py::test_a"]\n'
        '[[acceptance]]\nid = "A1"\ntext = "改 a"\n'
        '[[acceptance]]\nid = "A2"\ntext = "改 b"\n```\n', encoding="utf-8")
    (D / "02_task.md").write_text(
        '# c\n```toml\nid = "C-1"\nparent = "P-1"\ncovers = ["A1", "A2"]\n'
        'allow = ["scripts/a.py"]\nrequired_new_tests = ["tests/test_a.py::test_a"]\n```\n',
        encoding="utf-8")
    return W, D


def test_paper_lint(tmp_path, capsys):
    """paper-lint：原话逐字引、acceptance 全被 covers、allow、必做测试/无测试理由。"""
    W, D = _paper_fixture(tmp_path)
    assert sop.main(["paper-lint", "--workdir", str(W)]) == 0
    assert "[paper-lint] PASS" in capsys.readouterr().out
    res = sop.paper_lint(W)
    assert res["ok"] and not res["problems"]
    out = tmp_path / "lint.json"
    assert sop.main(["paper-lint", "--workdir", str(W), "--out", str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["ok"] is True
    capsys.readouterr()

    parent = W / "01_parent.md"
    ptxt = parent.read_text(encoding="utf-8")
    task = D / "02_task.md"
    ttxt = task.read_text(encoding="utf-8")

    # 原话没逐字引 → FAIL
    parent.write_text(ptxt.replace("> 你先把你修好", "> 你先改好"), encoding="utf-8")
    assert sop.main(["paper-lint", "--workdir", str(W)]) == 1
    assert "原话" in capsys.readouterr().out
    parent.write_text(ptxt, encoding="utf-8")

    # acceptance 没被 covers → FAIL
    task.write_text(ttxt.replace('covers = ["A1", "A2"]', 'covers = ["A1"]'), encoding="utf-8")
    assert sop.main(["paper-lint", "--workdir", str(W)]) == 1
    assert "A2" in capsys.readouterr().out
    task.write_text(ttxt, encoding="utf-8")

    # 缺 allow → FAIL
    task.write_text(ttxt.replace('allow = ["scripts/a.py"]\n', ''), encoding="utf-8")
    res = sop.paper_lint(W)
    assert not res["ok"] and any("allow" in p for p in res["problems"])
    task.write_text(ttxt, encoding="utf-8")

    # 既没有必做测试也没有无测试理由 → FAIL
    task.write_text(ttxt.replace('required_new_tests = ["tests/test_a.py::test_a"]\n', ''),
                    encoding="utf-8")
    res = sop.paper_lint(W)
    assert not res["ok"] and any("required_new_tests" in p for p in res["problems"])

    # 填 no_new_tests_reason 即可通过
    task.write_text(ttxt.replace('required_new_tests = ["tests/test_a.py::test_a"]',
                                 'no_new_tests_reason = "纯模板"'), encoding="utf-8")
    assert sop.paper_lint(W)["ok"]


def test_new_template(tmp_path, capsys):
    """new：生成任务单模板骨架（--out 或 workdir/child 位置约定）。"""
    import tomllib
    out = tmp_path / "subtasks" / "C-9" / "02_task.md"
    assert sop.main(["new", "--out", str(out), "--id", "C-9", "--parent", "P-1",
                     "--covers", "A1,A2", "--allow", "scripts/x.py",
                     "--tests", "tests/test_x.py::test_x"]) == 0
    txt = out.read_text(encoding="utf-8")
    td = sop.load_toml(out)
    assert td == tomllib.loads(txt.split("```toml\n", 1)[1].split("```", 1)[0])
    assert td["id"] == "C-9" and td["parent"] == "P-1"
    assert td["covers"] == ["A1", "A2"]
    assert td["allow"] == ["scripts/x.py"]
    assert td["required_new_tests"] == ["tests/test_x.py::test_x"]
    assert "## 改什么" in txt and "## 怎么验" in txt and "## 不动什么" in txt

    # 已存在不覆盖
    out.write_text("keep", encoding="utf-8")
    assert sop.main(["new", "--out", str(out), "--id", "C-9"]) == 1
    assert out.read_text(encoding="utf-8") == "keep"

    # workdir + child 位置约定；不给测试时给无测试理由位
    W = tmp_path / "W"
    assert sop.main(["new", "--workdir", str(W), "--child", "C-10", "--parent", "P-1",
                     "--reason", "只改文档"]) == 0
    p2 = W / "subtasks" / "C-10" / "02_task.md"
    assert p2.exists()
    td2 = sop.load_toml(p2)
    assert td2["id"] == "C-10" and "allow" in td2
    assert td2["no_new_tests_reason"] == "只改文档"
    assert "required_new_tests" not in td2
