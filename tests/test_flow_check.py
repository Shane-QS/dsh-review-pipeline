# -*- coding: utf-8 -*-
"""flow_check 的确定性单测（0 token）。"""
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import flow_check as fc


PASS_LOG = "[assert] TREE_HASH: %s\n[assert] VERDICT: PASS\n" % ("a" * 40)


def _pass_json(p, stage=None, task_sha=None, orig_sha=None):
    d = {"verdict": "PASS"}
    if stage:
        d["_stage"] = stage
    if task_sha or orig_sha:
        d["_inputs"] = {}
        if task_sha:
            d["_inputs"]["task_sha"] = task_sha
        if orig_sha:
            d["_inputs"]["orig_sha"] = orig_sha
    p.write_text(json.dumps(d), encoding="utf-8")


def _mk_child(d):
    d.mkdir(parents=True, exist_ok=True)
    (d / "01_orig.txt").write_text("orig", encoding="utf-8")
    (d / "02_task.md").write_text("task", encoding="utf-8")
    tsha = hashlib.sha256(b"task").hexdigest()
    _pass_json(d / "03_draft.json", "draft", tsha, hashlib.sha256(b"orig").hexdigest())
    (d / "04_assert.log").write_text(PASS_LOG, encoding="utf-8")
    _obj = {"verdict": "PASS", "_stage": "review",
            "_inputs": {"task_sha": hashlib.sha256(b"task").hexdigest()}}
    (d / "05_review.json").write_text(json.dumps(_obj), encoding="utf-8")


def test_single_ok(tmp_path):
    _mk_child(tmp_path)
    ok, missing = fc.check_single(tmp_path)
    assert not missing


def test_single_missing(tmp_path):
    (tmp_path / "02_task.md").write_text("task", encoding="utf-8")
    ok, missing = fc.check_single(tmp_path)
    assert missing


def test_single_assert_fail(tmp_path):
    _mk_child(tmp_path)
    (tmp_path / "04_assert.log").write_text("[assert] VERDICT: FAIL\n", encoding="utf-8")
    ok, missing = fc.check_single(tmp_path)
    assert any("VERDICT: PASS" in x for x in missing)


def test_parent_ok(tmp_path):
    (tmp_path / "00_orig.txt").write_text("orig", encoding="utf-8")
    (tmp_path / "00_kb.md").write_text("kb", encoding="utf-8")
    (tmp_path / "01_parent.md").write_text("parent", encoding="utf-8")
    (tmp_path / "03_split.json").write_text(json.dumps({"ok": True}), encoding="utf-8")
    _pass_json(tmp_path / "03_plan_review.json", "plan",
               hashlib.sha256(b"parent").hexdigest(),
               hashlib.sha256(b"orig").hexdigest())
    _mk_child(tmp_path / "subtasks" / "S01")
    (tmp_path / "integration").mkdir()
    (tmp_path / "integration" / "04_assert.log").write_text(PASS_LOG, encoding="utf-8")
    _pass_json(tmp_path / "integration" / "05_review.json", "integration")
    ok, missing = fc.check_parent(tmp_path)
    assert not missing


def test_parent_missing_split(tmp_path):
    (tmp_path / "00_orig.txt").write_text("orig", encoding="utf-8")
    (tmp_path / "00_kb.md").write_text("kb", encoding="utf-8")
    (tmp_path / "01_parent.md").write_text("parent", encoding="utf-8")
    (tmp_path / "subtasks").mkdir()
    ok, missing = fc.check_parent(tmp_path)
    assert any("03_split.json" in x for x in missing)


def test_pass_with_skip_is_not_pass(tmp_path):
    _mk_child(tmp_path)
    (tmp_path / "04_assert.log").write_text("[assert] VERDICT: PASS_WITH_SKIP\n", encoding="utf-8")
    _ok, missing = fc.check_single(tmp_path)
    assert any("VERDICT: PASS" in x for x in missing)

def test_parent_requires_passed_tests(tmp_path):
    (tmp_path / "00_orig.txt").write_text("orig", encoding="utf-8")
    (tmp_path / "00_kb.md").write_text("kb", encoding="utf-8")
    (tmp_path / "01_parent.md").write_text(
        '# p\n```toml\nid = "T-1"\nrequired_new_tests = ["tests/t.py::test_a"]\n```\n', encoding="utf-8")
    (tmp_path / "03_split.json").write_text(json.dumps({"ok": True}), encoding="utf-8")
    _pass_json(tmp_path / "03_plan_review.json", "plan",
               hashlib.sha256((tmp_path / "01_parent.md").read_text(encoding="utf-8").encode("utf-8")).hexdigest(),
               hashlib.sha256(b"orig").hexdigest())
    _mk_child(tmp_path / "subtasks" / "S01")
    (tmp_path / "integration").mkdir()
    log = tmp_path / "integration" / "04_assert.log"
    log.write_text(PASS_LOG + "[assert] PASSED_TESTS: tests/t.py::test_a\n", encoding="utf-8")
    _pass_json(tmp_path / "integration" / "05_review.json", "integration")
    _ok, missing = fc.check_parent(tmp_path)
    assert not missing
    log.write_text(PASS_LOG + "[assert] PASSED_TESTS: tests/t.py::test_b\n", encoding="utf-8")
    _ok, missing = fc.check_parent(tmp_path)
    assert any("test_a" in x for x in missing)

def test_kb_missing_is_fail(tmp_path):
    (tmp_path / "00_orig.txt").write_text("orig", encoding="utf-8")
    (tmp_path / "01_parent.md").write_text("parent", encoding="utf-8")
    (tmp_path / "03_split.json").write_text(json.dumps({"ok": True}), encoding="utf-8")
    _pass_json(tmp_path / "03_plan_review.json", "plan",
               hashlib.sha256(b"parent").hexdigest(),
               hashlib.sha256(b"orig").hexdigest())
    _mk_child(tmp_path / "subtasks" / "S01")
    (tmp_path / "integration").mkdir()
    (tmp_path / "integration" / "04_assert.log").write_text(PASS_LOG, encoding="utf-8")
    _pass_json(tmp_path / "integration" / "05_review.json", "integration")
    _ok, missing = fc.check_parent(tmp_path)
    assert any("00_kb.md" in x for x in missing)


def test_inputs_task_sha_binding(tmp_path):
    _mk_child(tmp_path)
    _ok, missing = fc.check_single(tmp_path)
    assert not missing
    p = tmp_path / "05_review.json"
    obj = json.loads(p.read_text(encoding="utf-8"))
    obj["_inputs"]["task_sha"] = "0" * 64
    p.write_text(json.dumps(obj), encoding="utf-8")
    _ok, missing = fc.check_single(tmp_path)
    assert any("task_sha" in x for x in missing)


def test_orig_sha_binding(tmp_path):
    d = tmp_path / "child"
    _mk_child(d)
    _ok, missing = fc.check_single(d)
    assert not missing
    (d / "01_orig.txt").write_text("changed", encoding="utf-8")
    _ok, missing = fc.check_single(d)
    assert any("03_draft.json" in x and "orig_sha" in x for x in missing)

    pd = tmp_path / "parent"
    pd.mkdir()
    (pd / "00_orig.txt").write_text("orig", encoding="utf-8")
    (pd / "00_kb.md").write_text("kb", encoding="utf-8")
    (pd / "01_parent.md").write_text("parent", encoding="utf-8")
    (pd / "03_split.json").write_text(json.dumps({"ok": True}), encoding="utf-8")
    _pass_json(pd / "03_plan_review.json", "plan",
               hashlib.sha256(b"parent").hexdigest(),
               hashlib.sha256(b"orig").hexdigest())
    _mk_child(pd / "subtasks" / "S01")
    (pd / "integration").mkdir()
    (pd / "integration" / "04_assert.log").write_text(PASS_LOG, encoding="utf-8")
    _pass_json(pd / "integration" / "05_review.json", "integration")
    _ok, missing = fc.check_parent(pd)
    assert not missing
    (pd / "00_orig.txt").write_text("changed", encoding="utf-8")
    _ok, missing = fc.check_parent(pd)
    assert any("03_plan_review.json" in x and "orig_sha" in x for x in missing)


def test_draft_task_sha_binding(tmp_path):
    d = tmp_path / "child"
    _mk_child(d)
    _ok, missing = fc.check_single(d)
    assert not missing
    p = d / "03_draft.json"
    obj = json.loads(p.read_text(encoding="utf-8"))
    obj["_inputs"]["task_sha"] = "0" * 64
    p.write_text(json.dumps(obj), encoding="utf-8")
    _ok, missing = fc.check_single(d)
    assert any("03_draft.json" in x and "task_sha" in x for x in missing)

    pd = tmp_path / "parent"
    pd.mkdir()
    (pd / "01_parent.md").write_text("parent", encoding="utf-8")
    (pd / "03_plan_review.json").write_text(json.dumps(
        {"verdict": "PASS", "_stage": "plan", "_inputs": {"task_sha": "0" * 64}}),
        encoding="utf-8")
    _ok, missing = fc.check_parent(pd)
    assert any("03_plan_review.json" in x and "task_sha" in x for x in missing)


def test_ledger_out_sha_crosscheck(tmp_path):
    _mk_child(tmp_path)
    led = tmp_path / "ledger.jsonl"
    rows = []
    for fn in ("03_draft.json", "05_review.json"):
        obj = json.loads((tmp_path / fn).read_text(encoding="utf-8"))
        sha = hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
        rows.append({"out_sha": sha})
    led.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    _ok, missing = fc.check_single(tmp_path, ledger_path=led)
    assert not missing
    led.write_text("", encoding="utf-8")
    _ok, missing = fc.check_single(tmp_path, ledger_path=led)
    assert any("out_sha" in x for x in missing)
