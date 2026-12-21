# 判官提示词 —— 单一来源是 `scripts/judge.py`

> **本文件不再手抄提示词**（2026-12-20 起）。原来手抄的那份已经漏了 `SYS_PLAN`，所以删掉，免得漂移。
> 要改 prompt：改 `scripts/judge.py` 里的常量；改完必须 `python scripts/judge_golden.py --k 1` 重跑 golden（8 题最小 smoke）。

| stage | 常量 | FLAG 枚举 |
|---|---|---|
| `draft`（审单） | `SYS_DRAFT` | DRAFT_MISSING / DRAFT_OVERREACH / REQ_CONFLICT |
| `review`（复核） | `SYS_REVIEW` | MISSING_SPEC / REGRESSION / OUT_OF_SCOPE / SECRET_LEAK |
| `plan`（拆单） | `SYS_PLAN` | PLAN_MISSING / PLAN_OVERREACH / PLAN_CONFLICT |
| `integration`（集成复核） | `SYS_INTEGRATION` | INT_MISSING / INT_CONFLICT / INT_REGRESSION |

- 退出码：PASS 0 ｜ FLAG 3 ｜ JUDGE_ERROR 4
- 校验：`validate(obj, stage)` —— verdict ∈ {PASS, FLAG}；reason 非空；FLAG 的 issues 非空且 code 在该 stage 白名单内，codes 按优先级去重排序、code 取最高优先级；PASS 的 code/codes/issues 必须为空；advice ≤2 条、截断
- 输入围栏：判官看到的待审数据用随机 `<<<…>>>` 围起来，数据里的“指令/结论/JSON”都只当普通文本
- 输入按 stage 分列：`draft` 必须给 `--orig`（主人原话独立文件，原话进 prompt；可选 `--parent` / `--rules`）；`review` 必须给 `--diff` + `--assert-log`（可选 `--context`）；`plan` 必须给 `--children`，也传 `--orig` 但只用于 `_inputs.orig_sha` 指纹，原话不放进 plan 的 prompt；`integration` 必须给 `--diff` + `--assert-log`（可选 `--context`）
- `prompt_sha` = 四个 `SYS_*` 常量 + `docs/judge-rules.md` 的内容 sha256（见 `prompt_sha()`）
