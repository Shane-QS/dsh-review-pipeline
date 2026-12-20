"""exec_score：执行层错误台账/打分/提示 的单测（不联网）。"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import exec_score as es


def test_add_and_report(tmp_path):
    p = tmp_path / "e.jsonl"
    es.add("m1", "x", severity=2, path=p)
    es.add("m1", "y", severity=1, path=p)
    sc = es.scores(path=p)
    assert sc["m1"]["events"] == 2
    assert sc["m1"]["score"] == 70
    txt = "\n".join(es.report_lines(path=p))
    assert "m1" in txt


def test_over_limit_alert(tmp_path):
    p = tmp_path / "e.jsonl"
    for _ in range(5):
        es.add("m2", "x", severity=2, path=p)
    sc = es.scores(path=p)
    assert sc["m2"]["events"] == 5
    assert es.alerts(sc) == ["m2"]


def test_monthly_review_section(tmp_path):
    import model_review as mr
    p = tmp_path / "l.jsonl"
    rows = [
        {"ts": "2026-12-21T00:00:00", "stage": "review", "task": "T-1", "verdict": "FLAG"},
        {"ts": "2026-12-21T00:01:00", "stage": "review", "task": "T-1", "verdict": "PASS"},
    ]
    p.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    txt = "\n".join(mr.exec_section(path=p))
    assert "执行层打分" in txt
    assert "换强模型" in txt and "golden" in txt

def test_month_filter(tmp_path, capsys):
    p = tmp_path / "e.jsonl"
    es.add("m6", "old", severity=3, month="2020-01", path=p)
    es.add("m6", "new", severity=1, path=p)
    rc = es.main(["--report", "--path", str(p)])
    out = capsys.readouterr().out
    assert rc == 0
    assert "| m6 | 1 |" in out
    rc = es.main(["--check", "--path", str(p)])
    assert rc == 0

def test_derive_pass_rate(tmp_path):
    p = tmp_path / "ledger.jsonl"
    rows = [
        {"ts": "2026-12-01T00:00:00", "stage": "review", "task": "T-1", "verdict": "PASS"},
        {"ts": "2026-12-02T00:00:00", "stage": "review", "task": "T-2", "verdict": "FLAG"},
        {"ts": "2026-12-02T00:10:00", "stage": "review", "task": "T-2", "verdict": "PASS"},
        {"ts": "2026-11-02T00:00:00", "stage": "review", "task": "T-9", "verdict": "FLAG"},
    ]
    p.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    d = es.derive(month="2026-12", path=p)
    assert d["tasks"] == 2 and d["first_pass"] == 1 and d["score"] == 50 and d["flags"] == 1


def test_live_alert(tmp_path):
    now = es.dt.date.today().strftime("%Y-%m")
    p = tmp_path / "ledger.jsonl"
    rows = [{"ts": now + "-01T00:00:00", "stage": "review", "task": "T-9", "verdict": "FLAG"}]
    p.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    assert es.live_alert(path=p) != ""

def test_live_alert_counts_manual_errors(tmp_path):
    now = es.dt.date.today().strftime("%Y-%m")
    led = tmp_path / "l.jsonl"
    led.write_text("", encoding="utf-8")
    err = tmp_path / "e.jsonl"
    rows = [{"ts": now + "-01T00:00:00", "month": now, "model": "m", "severity": 2, "note": "x"} for _ in range(3)]
    err.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    assert es.live_alert(path=led, err_path=err) != ""
