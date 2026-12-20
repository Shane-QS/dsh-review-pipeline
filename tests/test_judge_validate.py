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
    assert judge.validate({"verdict": "FLAG", "code": "DRAFT_MISSING", "reason": "x"}, "draft") is None
    assert judge.validate({"verdict": "FLAG", "code": "MISSING_SPEC", "reason": "x"}, "review") is None
    assert judge.validate({"verdict": "FLAG", "code": "PLAN_MISSING", "reason": "x"}, "plan") is None


def test_cross_stage_code_rejected():
    assert judge.validate({"verdict": "FLAG", "code": "PLAN_MISSING", "reason": "x"}, "draft")
    assert judge.validate({"verdict": "FLAG", "code": "DRAFT_MISSING", "reason": "x"}, "review")
    assert judge.validate({"verdict": "FLAG", "code": "MISSING_SPEC", "reason": "x"}, "plan")


def test_pass_must_have_null_code():
    assert judge.validate({"verdict": "PASS", "code": "REGRESSION"}, "review")


def test_unknown_verdict():
    assert judge.validate({"verdict": "MAYBE"}, "draft")


def test_advice_type_and_truncate():
    assert judge.validate({"verdict": "PASS", "code": None, "advice": "x"}, "draft")
    obj = {"verdict": "PASS", "code": None, "advice": ["a", "b", "c"]}
    assert judge.validate(obj, "draft") is None
    assert obj["advice"] == ["a", "b"]


def test_integration_codes():
    for code in ("INT_MISSING", "INT_CONFLICT", "INT_REGRESSION"):
        assert judge.validate({"verdict": "FLAG", "code": code, "reason": "x"}, "integration") is None
    assert judge.validate({"verdict": "FLAG", "code": "MISSING_SPEC", "reason": "x"}, "integration")


def test_codes_multi():
    assert judge.validate({"verdict": "FLAG", "code": "INT_CONFLICT",
                           "codes": ["INT_CONFLICT", "INT_MISSING"], "reason": "x"}, "integration") is None
    assert judge.validate({"verdict": "FLAG", "code": "INT_CONFLICT", "codes": ["INT_CONFLICT"],
                           "reason": "x"}, "integration") is None
    assert judge.validate({"verdict": "FLAG", "code": "INT_CONFLICT", "codes": ["INT_MISSING"],
                           "reason": "x"}, "integration") is not None
    assert judge.validate({"verdict": "FLAG", "code": "INT_CONFLICT", "codes": ["NOPE"],
                           "reason": "x"}, "integration") is not None
    assert judge.validate({"verdict": "PASS", "code": None, "codes": ["INT_MISSING"],
                           "reason": "x"}, "integration") is not None
    assert judge.validate({"verdict": "PASS", "code": None, "codes": [], "reason": "x"},
                          "integration") is None

def test_issues_multi():
    obj = {"verdict": "FLAG",
           "issues": [{"code": "INT_CONFLICT", "reason": "a"}, {"code": "INT_MISSING", "reason": "b"}],
           "reason": "x"}
    assert judge.validate(obj, "integration") is None
    assert obj["codes"] == ["INT_CONFLICT", "INT_MISSING"]
    assert obj["code"] == "INT_CONFLICT"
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