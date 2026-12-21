# -*- coding: utf-8 -*-
"""judge.validate() 的确定性单测（0 token）。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import judge


def test_pass_all_stages():
    for st in ("draft", "review", "plan"):
        assert judge.validate({"verdict": "PASS", "code": None, "reason": "x"}, st) is None


def test_flag_codes_per_stage():
    assert judge.validate({"verdict": "FLAG", "code": "DRAFT_MISSING", "reason": "x",
                           "codes": ["DRAFT_MISSING"],
                           "issues": [{"code": "DRAFT_MISSING", "reason": "r"}]}, "draft") is None
    assert judge.validate({"verdict": "FLAG", "code": "MISSING_SPEC", "reason": "x",
                           "codes": ["MISSING_SPEC"],
                           "issues": [{"code": "MISSING_SPEC", "reason": "r"}]}, "review") is None
    assert judge.validate({"verdict": "FLAG", "code": "PLAN_MISSING", "reason": "x",
                           "codes": ["PLAN_MISSING"],
                           "issues": [{"code": "PLAN_MISSING", "reason": "r"}]}, "plan") is None


def test_cross_stage_code_rejected():
    assert judge.validate({"verdict": "FLAG", "code": "PLAN_MISSING", "reason": "x",
                           "codes": ["PLAN_MISSING"],
                           "issues": [{"code": "PLAN_MISSING", "reason": "r"}]}, "draft")
    assert judge.validate({"verdict": "FLAG", "code": "DRAFT_MISSING", "reason": "x",
                           "codes": ["DRAFT_MISSING"],
                           "issues": [{"code": "DRAFT_MISSING", "reason": "r"}]}, "review")
    assert judge.validate({"verdict": "FLAG", "code": "MISSING_SPEC", "reason": "x",
                           "codes": ["MISSING_SPEC"],
                           "issues": [{"code": "MISSING_SPEC", "reason": "r"}]}, "plan")


def test_pass_must_have_null_code():
    assert judge.validate({"verdict": "PASS", "code": "REGRESSION"}, "review")


def test_unknown_verdict():
    assert judge.validate({"verdict": "MAYBE"}, "draft")


def test_advice_type_and_truncate():
    assert judge.validate({"verdict": "PASS", "code": None, "reason": "x", "advice": "x"}, "draft")
    obj = {"verdict": "PASS", "code": None, "reason": "x", "advice": ["a", "b", "c"]}
    assert judge.validate(obj, "draft") is None
    assert obj["advice"] == ["a", "b"]


def test_integration_codes():
    for code in ("INT_MISSING", "INT_CONFLICT", "INT_REGRESSION"):
        assert judge.validate({"verdict": "FLAG", "code": code, "reason": "x",
                               "codes": [code],
                               "issues": [{"code": code, "reason": "r"}]}, "integration") is None
    assert judge.validate({"verdict": "FLAG", "code": "MISSING_SPEC", "reason": "x",
                           "codes": ["MISSING_SPEC"],
                           "issues": [{"code": "MISSING_SPEC", "reason": "r"}]}, "integration")


def test_codes_multi():
    assert judge.validate({"verdict": "FLAG", "code": "INT_CONFLICT",
                           "codes": ["INT_CONFLICT", "INT_MISSING"], "reason": "x",
                           "issues": [{"code": "INT_CONFLICT", "reason": "a"},
                                      {"code": "INT_MISSING", "reason": "b"}]}, "integration") is None
    assert judge.validate({"verdict": "FLAG", "code": "INT_CONFLICT", "codes": ["INT_CONFLICT"],
                           "reason": "x",
                           "issues": [{"code": "INT_CONFLICT", "reason": "a"}]}, "integration") is None
    assert judge.validate({"verdict": "FLAG", "code": "INT_CONFLICT", "codes": ["INT_MISSING"],
                           "reason": "x",
                           "issues": [{"code": "INT_CONFLICT", "reason": "a"},
                                      {"code": "INT_MISSING", "reason": "b"}]}, "integration") is not None
    assert judge.validate({"verdict": "FLAG", "code": "INT_CONFLICT", "codes": ["NOPE"],
                           "reason": "x",
                           "issues": [{"code": "INT_CONFLICT", "reason": "a"}]}, "integration") is not None
    assert judge.validate({"verdict": "PASS", "code": None, "codes": ["INT_MISSING"],
                           "reason": "x"}, "integration") is not None
    assert judge.validate({"verdict": "PASS", "code": None, "codes": [], "reason": "x"},
                          "integration") is None

def test_issues_multi():
    obj = {"verdict": "FLAG",
           "code": "INT_CONFLICT",
           "codes": ["INT_CONFLICT", "INT_MISSING"],
           "issues": [{"code": "INT_CONFLICT", "reason": "a"}, {"code": "INT_MISSING", "reason": "b"}],
           "reason": "x"}
    assert judge.validate(obj, "integration") is None
    assert obj["codes"] == ["INT_CONFLICT", "INT_MISSING"]
    assert obj["code"] == "INT_CONFLICT"
    # 不再自动补全：缺 code 或 codes 直接判错
    assert judge.validate({"verdict": "FLAG", "reason": "x",
                           "codes": ["INT_CONFLICT", "INT_MISSING"],
                           "issues": [{"code": "INT_CONFLICT", "reason": "a"},
                                      {"code": "INT_MISSING", "reason": "b"}]},
                          "integration") is not None
    assert judge.validate({"verdict": "FLAG", "reason": "x",
                           "code": "INT_CONFLICT",
                           "issues": [{"code": "INT_CONFLICT", "reason": "a"},
                                      {"code": "INT_MISSING", "reason": "b"}]},
                          "integration") is not None
    assert judge.validate({"verdict": "FLAG", "issues": [{"code": "NOPE", "reason": "a"}]},
                          "integration") is not None
    assert judge.validate({"verdict": "PASS", "code": None,
                           "issues": [{"code": "INT_MISSING", "reason": "a"}]}, "integration") is not None

def test_codes_must_match_issues():
    obj = {"verdict": "FLAG", "code": "INT_CONFLICT",
           "codes": ["INT_CONFLICT"],
           "issues": [{"code": "INT_CONFLICT", "reason": "a"},
                      {"code": "INT_MISSING", "reason": "b"}]}
    assert judge.validate(obj, "integration") is not None


def test_validate_strict_flag_and_order():
    # FLAG 必须 issues 非空
    assert judge.validate({"verdict": "FLAG", "code": "DRAFT_MISSING", "reason": "x"}, "draft") is not None
    assert judge.validate({"verdict": "FLAG", "code": "DRAFT_MISSING", "reason": "x",
                           "issues": []}, "draft") is not None
    assert judge.validate({"verdict": "FLAG", "code": "DRAFT_MISSING", "reason": "x",
                           "issues": None}, "draft") is not None
    # 每条 issue 的 reason 必须非空字符串
    assert judge.validate({"verdict": "FLAG", "code": "DRAFT_MISSING", "reason": "x",
                           "issues": [{"code": "DRAFT_MISSING", "reason": ""}]}, "draft") is not None
    assert judge.validate({"verdict": "FLAG", "code": "DRAFT_MISSING", "reason": "x",
                           "issues": [{"code": "DRAFT_MISSING", "reason": "   "}]}, "draft") is not None
    assert judge.validate({"verdict": "FLAG", "code": "DRAFT_MISSING", "reason": "x",
                           "issues": [{"code": "DRAFT_MISSING"}]}, "draft") is not None
    # FLAG 必须显式给出 code/codes，不自动补全；code 必须等于 codes[0]
    ok_issue = [{"code": "DRAFT_MISSING", "reason": "r"}]
    assert judge.validate({"verdict": "FLAG", "reason": "x", "issues": ok_issue,
                           "code": "DRAFT_MISSING"}, "draft") is not None
    assert judge.validate({"verdict": "FLAG", "reason": "x", "issues": ok_issue,
                           "codes": ["DRAFT_MISSING"]}, "draft") is not None
    assert judge.validate({"verdict": "FLAG", "reason": "x", "issues": ok_issue,
                           "codes": ["DRAFT_MISSING"], "code": None}, "draft") is not None
    assert judge.validate({"verdict": "FLAG", "reason": "x", "issues": ok_issue,
                           "codes": None, "code": "DRAFT_MISSING"}, "draft") is not None
    assert judge.validate({"verdict": "FLAG", "reason": "x", "issues": ok_issue,
                           "codes": ["DRAFT_MISSING"], "code": "DRAFT_MISSING"},
                          "draft") is None
    # 顶层 reason 必须非空
    for bad in (None, "", "   "):
        assert judge.validate({"verdict": "PASS", "code": None, "codes": [], "issues": [],
                               "reason": bad}, "review") is not None
        assert judge.validate({"verdict": "FLAG", "code": "SECRET_LEAK", "codes": ["SECRET_LEAK"],
                               "issues": [{"code": "SECRET_LEAK", "reason": "r"}],
                               "reason": bad}, "review") is not None
    # codes 等于 issues 去重并按各 stage 优先级排序
    assert judge.validate({
        "verdict": "FLAG", "reason": "x",
        "issues": [{"code": "INT_MISSING", "reason": "a"},
                   {"code": "INT_CONFLICT", "reason": "b"},
                   {"code": "INT_MISSING", "reason": "c"},
                   {"code": "INT_REGRESSION", "reason": "d"}],
        "codes": ["INT_REGRESSION", "INT_CONFLICT", "INT_MISSING"],
        "code": "INT_REGRESSION",
    }, "integration") is None
    # 顺序错 / 含重复 / 缺项 都被拒
    for bad_codes in (["INT_CONFLICT", "INT_REGRESSION", "INT_MISSING"],
                      ["INT_REGRESSION", "INT_REGRESSION", "INT_CONFLICT", "INT_MISSING"],
                      ["INT_REGRESSION", "INT_CONFLICT"]):
        assert judge.validate({
            "verdict": "FLAG", "reason": "x",
            "issues": [{"code": "INT_REGRESSION", "reason": "a"},
                       {"code": "INT_CONFLICT", "reason": "b"},
                       {"code": "INT_MISSING", "reason": "c"}],
            "codes": bad_codes, "code": "INT_REGRESSION",
        }, "integration") is not None
    # code 必须等于最高优先级者
    assert judge.validate({
        "verdict": "FLAG", "reason": "x",
        "issues": [{"code": "INT_CONFLICT", "reason": "b"},
                   {"code": "INT_MISSING", "reason": "c"}],
        "codes": ["INT_CONFLICT", "INT_MISSING"], "code": "INT_MISSING",
    }, "integration") is not None
    assert judge.validate({
        "verdict": "FLAG", "reason": "x",
        "issues": [{"code": "INT_CONFLICT", "reason": "b"},
                   {"code": "INT_REGRESSION", "reason": "c"}],
        "codes": ["INT_REGRESSION", "INT_CONFLICT"], "code": "INT_CONFLICT",
    }, "integration") is not None
    # 各 stage 优先级序列
    cases = {
        "draft": ["REQ_CONFLICT", "DRAFT_MISSING", "DRAFT_OVERREACH"],
        "review": ["SECRET_LEAK", "REGRESSION", "MISSING_SPEC", "OUT_OF_SCOPE"],
        "plan": ["PLAN_CONFLICT", "PLAN_MISSING", "PLAN_OVERREACH"],
        "integration": ["INT_REGRESSION", "INT_CONFLICT", "INT_MISSING"],
    }
    for stage, order in cases.items():
        issues = [{"code": c, "reason": "r " + c} for c in reversed(order)]
        obj = {"verdict": "FLAG", "reason": "x", "issues": issues,
               "codes": order, "code": order[0]}
        assert judge.validate(obj, stage) is None, stage
        bad = {"verdict": "FLAG", "reason": "x", "issues": issues,
               "codes": list(reversed(order)), "code": order[0]}
        assert judge.validate(bad, stage) is not None, stage
    # PASS: code 为空（None/"null"/""），codes/issues 为空（None 或 []）
    for code in (None, "null", ""):
        for codes in (None, []):
            for issues in (None, []):
                assert judge.validate({"verdict": "PASS", "code": code, "codes": codes,
                                       "issues": issues, "reason": "x"}, "review") is None
    assert judge.validate({"verdict": "PASS", "code": "DRAFT_MISSING", "codes": [],
                           "issues": [], "reason": "x"}, "review") is not None
    assert judge.validate({"verdict": "PASS", "code": None, "codes": ["REGRESSION"],
                           "issues": [], "reason": "x"}, "review") is not None
    assert judge.validate({"verdict": "PASS", "code": None, "codes": [],
                           "issues": [{"code": "REGRESSION", "reason": "r"}],
                           "reason": "x"}, "review") is not None
