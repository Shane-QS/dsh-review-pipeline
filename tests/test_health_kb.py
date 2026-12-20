# -*- coding: utf-8 -*-
"""pipeline_health / kb_lookup 的确定性单测（0 token）。"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import pipeline_health as hp
import kb_lookup as kb


def test_health_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(hp, "LEDGER", tmp_path / "l.jsonl")
    monkeypatch.setattr(hp, "ROUNDS", tmp_path / "r.json")
    monkeypatch.setattr(hp, "LATEST", tmp_path / "latest.json")
    monkeypatch.setattr(hp, "KBLOG", tmp_path / "kb.jsonl")
    metrics, issues = hp.compute()
    assert metrics["calls"] == 0
    assert any("latest.json" in x for x in issues)


def test_health_redo_threshold(tmp_path, monkeypatch):
    lines = [json.dumps({"stage": "draft", "verdict": "FLAG", "code": "DRAFT_MISSING", "cost": 0.01})] * 25
    (tmp_path / "l.jsonl").write_text("\n".join(lines), encoding="utf-8")
    monkeypatch.setattr(hp, "LEDGER", tmp_path / "l.jsonl")
    monkeypatch.setattr(hp, "ROUNDS", tmp_path / "r.json")
    monkeypatch.setattr(hp, "LATEST", tmp_path / "latest.json")
    monkeypatch.setattr(hp, "KBLOG", tmp_path / "kb.jsonl")
    metrics, issues = hp.compute()
    assert metrics["redo_draft_rate"] == 1.0
    assert any("REDO_DRAFT" in x for x in issues)


def test_kb_grep(tmp_path, monkeypatch):
    f = tmp_path / "lessons.md"
    f.write_text("# 教训\n- 拆单 要 验收 覆盖\n- 其他\n", encoding="utf-8")
    monkeypatch.setattr(kb, "GOV_FILES", [f])
    hits = kb.grep_gov("拆单 验收")
    assert hits and "拆单" in hits[0][2]


def test_kb_extract_json_and_render():
    s = "jieba log line\n{\"hits\": [{\"rank\": 1, \"title\": \"T\", \"path\": \"p\", \"score\": -1, \"text\": \"x\", \"source\": \"s\"}], \"miss\": false}"
    d = kb._extract_json(s)
    assert d and d["hits"][0]["title"] == "T"
    out = kb._render_hits(d)
    assert "T" in out and "x" in out


def test_kb_extract_json_bad():
    assert kb._extract_json("no json here") is None
