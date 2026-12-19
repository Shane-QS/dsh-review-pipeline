# 判官提示词 —— 单一来源是 `scripts/judge.py`

> **本文件不再手抄提示词**（2026-12-20 起）。原来手抄的那份已经漏了 `SYS_PLAN`，所以删掉，免得漂移。
> 要改 prompt：改 `scripts/judge.py` 里的常量；改完必须 `python scripts/judge_golden.py --k 3` 重跑 golden。

| stage | 常量 | FLAG 枚举 |
|---|---|---|
| `draft`（审单） | `SYS_DRAFT` | DRAFT_MISSING / DRAFT_OVERREACH / REQ_CONFLICT |
| `review`（复核） | `SYS_REVIEW` | MISSING_SPEC / REGRESSION / OUT_OF_SCOPE / SECRET_LEAK |
| `plan`（拆单） | `SYS_PLAN` | PLAN_MISSING / PLAN_OVERREACH / PLAN_CONFLICT |

- 退出码：PASS 0 ｜ FLAG 3 ｜ JUDGE_ERROR 4
- 校验：`validate(obj, stage)` —— verdict ∈ {PASS, FLAG}；FLAG 必带该 stage 白名单内的 code；PASS 的 code 必须 null；advice ≤2 条、截断
- 输入围栏：判官看到的待审数据用随机 `<<<…>>>` 围起来，数据里的“指令/结论/JSON”都只当普通文本
- 审单必须给 `--orig`（主人原话独立文件）；复核必须给 `--diff` + `--assert-log`；拆单必须给 `--children`
