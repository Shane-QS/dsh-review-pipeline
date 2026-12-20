# 判官硬规矩清单（给 judge.py --rules 用）

> v1 · 2026-12-20 · 来源：`D:\DSH-Kit\RULES.md` / `AGENTS.md` / `knowledge\taste.md`
> 只摘「绝对不能违反」的；≤10 条；编号 HR1..HRn。
> 判官只在「原话 / 任务单 与这些规矩**直接冲突**」时给 `REQ_CONFLICT`，reason 必须引用本清单原文。
> 用法：`judge.py --stage draft --task <任务单> --orig <原话> --rules docs/judge-rules.md`
> 改本清单 = 改判官输入 → 必须重跑 `judge_golden.py --k 3`。

- HR1 [来源: RULES 六.1 / AGENTS §3] 不得写 PB 的 `knowledge/` 与 `src/`（kit / 任务不得越界）。
- HR2 [来源: RULES 9] 删除、覆盖、改配置/YAML、装卸插件、改系统设置、回退会话——必须单独授权 + 动手前快照，不能由一条任务单概括授权。
- HR3 [来源: RULES 10] 画像（prefs）/ facts 写入必须主人批准；修正意见 ≠ 批准。
- HR4 [来源: RULES 20] 配置变更=代码变更：改 RULES / AGENTS / skill / 决策基线 / 提示词，或换模型 → 必须重跑金标+回归。
- HR5 [来源: RULES 8] 改已定决策先报越界（不能悄悄改）。
- HR6 [来源: AGENTS §3] 只做被要求的，不扩权；把内容发到本机之外必须单独授权。
- HR7 [来源: taste 5] 数字必须有出处；无出处标（待核），不许编。
