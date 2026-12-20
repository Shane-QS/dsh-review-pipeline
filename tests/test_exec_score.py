"""exec_score：执行层错误台账/打分/提示 的单测（不联网）。"""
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
    p = tmp_path / "e.jsonl"
    for _ in range(5):
        es.add("m9", "x", severity=2, path=p)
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