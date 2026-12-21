# -*- coding: utf-8 -*-
"""plan_check.py 的确定性单测（0 token）。"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import plan_check as pc

PARENT = '''# 父任务单

```toml
id = "P-1"
allow = ["calc.py", "tests/test_calc.py"]
required_new_tests = ["tests/test_calc.py::test_sub"]
[[acceptance]]
id = "A1"
text = "加 sub"
[[acceptance]]
id = "A2"
text = "加 test_sub"
```
'''

C1 = '''# 子单 1

```toml
id = "P-1-01"
parent = "P-1"
covers = ["A1"]
depends_on = []
allow = ["calc.py"]
required_new_tests = ["tests/test_calc.py::test_sub"]
```
'''

C2 = '''# 子单 2

```toml
id = "P-1-02"
parent = "P-1"
covers = ["A2"]
depends_on = ["P-1-01"]
allow = ["tests/test_calc.py"]
required_new_tests = ["tests/test_calc.py::test_sub"]
```
'''


def _write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return str(p)


def _run(tmp_path, parent_text, children, backlog=None):
    par = _write(tmp_path, "parent.md", parent_text)
    cd = tmp_path / "sub"; cd.mkdir(exist_ok=True)
    for i, c in enumerate(children):
        (cd / ("c%d.md" % i)).write_text(c, encoding="utf-8")
    out = tmp_path / "out.json"
    args = ["--parent", par, "--children", str(cd), "--out", str(out)]
    if backlog is not None:
        bp = tmp_path / "backlog.json"
        bp.write_text(json.dumps(backlog, ensure_ascii=False), encoding="utf-8")
        args += ["--backlog", str(bp)]
    rc = pc.main(args)
    return rc, json.loads(out.read_text(encoding="utf-8"))


def test_ok(tmp_path):
    rc, res = _run(tmp_path, PARENT, [C1, C2])
    assert rc == 0 and res["ok"]
    assert res["order"] == ["P-1-01", "P-1-02"]


def test_missing_coverage(tmp_path):
    c2 = C2.replace('covers = ["A2"]', 'covers = ["A1"]')
    rc, res = _run(tmp_path, PARENT, [C1, c2])
    assert rc == 1
    assert any("A2" in x for x in res["problems"])


def test_bad_parent(tmp_path):
    c = C1.replace('parent = "P-1"', 'parent = "OTHER"')
    rc, res = _run(tmp_path, PARENT, [c])
    assert rc == 1
    assert any("parent" in x for x in res["problems"])


def test_cycle(tmp_path):
    c2 = C2.replace('depends_on = ["P-1-01"]', 'depends_on = ["P-1-02"]')
    c1 = C1.replace('depends_on = []', 'depends_on = ["P-1-02"]')
    rc, res = _run(tmp_path, PARENT, [c1, c2])
    assert rc == 1
    assert any("环" in x for x in res["problems"])


def test_allow_subset(tmp_path):
    c = C1.replace('allow = ["calc.py"]', 'allow = ["other.py"]')
    rc, res = _run(tmp_path, PARENT, [c])
    assert rc == 1
    assert any("allow" in x for x in res["problems"])


def test_sibling_overlap(tmp_path):
    c1 = C1.replace("depends_on = []", "depends_on = []").replace('allow = ["calc.py"]', 'allow = ["calc.py"]')
    c2 = C2.replace('depends_on = ["P-1-01"]', "depends_on = []").replace('allow = ["tests/test_calc.py"]', 'allow = ["calc.py"]')
    rc, res = _run(tmp_path, PARENT, [c1, c2])
    assert rc == 1
    assert any("重叠" in x for x in res["problems"])


def test_no_tests_no_reason(tmp_path):
    c = C1.replace('required_new_tests = ["tests/test_calc.py::test_sub"]', "")
    c2 = C2.replace('required_new_tests = ["tests/test_calc.py::test_sub"]', "")
    rc, res = _run(tmp_path, PARENT, [c, c2])
    assert rc == 1
    assert any("required_new_tests" in x or "no_new_tests_reason" in x for x in res["problems"])


def test_no_acceptance(tmp_path):
    p = PARENT.split("[[acceptance]]")[0] + "```\n"
    rc, res = _run(tmp_path, p, [C1])
    assert rc == 1
    assert any("acceptance" in x for x in res["problems"])


def test_children_dir_nested(tmp_path):
    par = _write(tmp_path, "parent.md", PARENT)
    for name, txt in (("P-1-01", C1), ("P-1-02", C2)):
        d = tmp_path / "subtasks" / name
        d.mkdir(parents=True, exist_ok=True)
        (d / "02_task.md").write_text(txt, encoding="utf-8")
    out = tmp_path / "out.json"
    rc = pc.main(["--parent", par, "--children", str(tmp_path / "subtasks"), "--out", str(out)])
    assert rc == 0
    d = json.loads(out.read_text(encoding="utf-8"))
    assert d["ok"] is True and len(d["children"]) == 2

def test_overlap_no_false_positive():
    assert pc.pat_overlap("src/*.py", "src/*.txt") is False
    assert pc.pat_overlap("src/*.py", "src/test_*.py") is True
    assert pc.pat_overlap("calc.py", "calc.py") is True

def test_depends_on_invalid(tmp_path):
    c2 = C2.replace('depends_on = ["P-1-01"]', 'depends_on = [""]')
    rc, res = _run(tmp_path, PARENT, [C1, c2])
    assert rc == 1
    assert any("不存在" in x for x in res["problems"])


def test_depends_on_scalar_empty(tmp_path):
    c1 = C1.replace('depends_on = []', 'depends_on = ""')
    rc, res = _run(tmp_path, PARENT, [c1, C2])
    assert rc == 1
    assert any("不存在" in x for x in res["problems"])


def test_backlog_open_requires_claim(tmp_path):
    parent = PARENT.replace(
        'required_new_tests = ["tests/test_calc.py::test_sub"]',
        'required_new_tests = ["tests/test_calc.py::test_sub"]\nclaims = ["F1"]\ndeferred = ["F2"]')
    backlog = [
        {"id": "F1", "title": "claimed", "status": "CLOSED"},
        {"id": "F2", "title": "deferred", "status": "OPEN"},
        {"id": "F3", "title": "missed", "status": "OPEN"},
        {"id": "F4", "title": "closed", "status": "CLOSED"},
    ]
    rc, res = _run(tmp_path, parent, [C1, C2], backlog=backlog)
    assert rc == 1
    assert res["backlog_unclaimed"] == ["F3"]
    assert any("F3" in x and "claims" in x for x in res["problems"])

    backlog[2]["status"] = "CLOSED"
    rc, res = _run(tmp_path, parent, [C1, C2], backlog=backlog)
    assert rc == 0 and res["ok"] is True
    assert res["backlog_unclaimed"] == []


def test_parent_requires_tests_or_reason(tmp_path):
    parent = PARENT.replace('required_new_tests = ["tests/test_calc.py::test_sub"]\n', "")
    rc, res = _run(tmp_path, parent, [C1, C2])
    assert rc == 1
    assert any("required_new_tests" in x or "no_new_tests_reason" in x for x in res["problems"])

    with_reason = parent.replace('allow = ', 'no_new_tests_reason = "父单只拆分不改代码"\nallow = ')
    rc, res = _run(tmp_path, with_reason, [C1, C2])
    assert rc == 0 and res["ok"]
