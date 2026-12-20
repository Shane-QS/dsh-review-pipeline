"""配置门禁（regress.check_fresh）的单测。"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import regress


def test_check_fresh_requires_all_pass(tmp_path, monkeypatch):
    g = tmp_path / "g.json"
    g.write_text(json.dumps([{"id": "x", "expected": "PASS"},
                             {"id": "y", "expected": "PASS"}]), encoding="utf-8")
    monkeypatch.setattr(regress, "GOLDEN", g)
    latest = tmp_path / "latest.json"
    monkeypatch.setattr(regress, "LATEST", latest)

    latest.write_text(json.dumps({
        "prompt_sha": regress.prompt_sha(), "golden_sha": regress.golden_sha(),
        "n": 2, "ok": 1, "k": 1}), encoding="utf-8")
    assert regress.check_fresh() == 1

    latest.write_text(json.dumps({
        "prompt_sha": regress.prompt_sha(), "golden_sha": regress.golden_sha(),
        "n": 2, "ok": 2, "k": 1}), encoding="utf-8")
    assert regress.check_fresh() == 0
