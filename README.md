# dsh-review-pipeline

DSH-Kit 的「**多模型评审流水线**」—— 一份独立存档（2026-12-19 从 DSH-Kit 抽出，宿主升级前留底）。

> 一条流水线：需求 → 拷打 → **任务单** → **审单判官**(大模型) → 用户确认 → **Round1 执行**(大模型) → **机器门禁** `assert.py`（没过 → 回滚进 Round2）→ **复核判官**(大模型)（FLAG 也回滚进 **Round2**，换模型）→ **熔断**（最多 3 轮）

## 这是什么（人话版）

**就是「让好几个 AI 互相把关，再动手写代码」的一套流程。**

1. 你提需求 → 我先把它写成一张**任务单**（要做什么、怎么验收）
2. **审单判官**（Claude）先看：跟你说的有没有出入？有没有漏？有就退回重写
3. **执行的 AI**（DeepSeek / GPT / Gemini）照着任务单去写代码
4. **机器门禁**自动检查：测试过没过、有没有改到不该改的地方、有没有漏密钥
5. **复核判官**（Claude）再看：改得对不对、有没有跑偏 → 不对就换一个 AI 再写一轮
6. 最多 3 轮，超了「**熔断**」停下来交给你拍板

涉及的大模型：
- **判官**：Claude Sonnet 5.5（审单 + 复核）
- **执行**：DeepSeek（Round1）/ GPT 或 Gemini（Round2）
- 花多少钱记在**账本**里（`docs/metrics/ledger.jsonl`）

> 下面是给机器看的详细说明（文件清单 / 用法 / 退出码）。看不懂就看这一节就够了。

## 目录

```
scripts/
  judge.py           审单 / 复核判官（OpenRouter，默认 Claude Sonnet 5.5）→ PASS 0 / FLAG 3 / JUDGE_ERROR 4
  judge_golden.py    golden set 校准（--k 3 = Pass^3）
  assert.py          机器门禁：基线 tag、allow、required_new_tests、AST 回归、密钥扫描、ruff
  flow_check.py      产物审计（.dsh-work/<tid>/ 01..05 在不在）
  ledger.py          账本 → docs/metrics/ledger.jsonl（按阶段 / 按任务汇总）
  round_guard.py     轮次 / 花费熔断（rounds>2 → exit 3，spent>cap → exit 4）
  run_with_guard.py  跑命令，无进展 180s 杀（125）/ 硬超时 1800s（124）
  model_review.py    月度模型价目重评 → docs/model-review/*.md
  claude_review.py   流程外第三方评审（claude 读文档提意见）
docs/
  流水线规则.md      规则本体（FLAG 枚举、快车道、熔断、评审轮次…）
  judge-prompts.md   判官系统提示词（SYS_DRAFT / SYS_REVIEW）
  任务单模板.md      toml 任务单模板
  模型选型.md        当前模型分工与价格
  golden/judge-golden.json   golden 题集（12 题：审单 5 + 复核 7）
  golden/result-*.json       golden 跑分记录
  metrics/ledger.jsonl       账本
  metrics/rounds.json        轮次/花费状态
  reviews/                   三轮 r3 评审 + Opus prompt 评审
  KIT-项目记录.md            这条流水线是怎么做出来的（进化史）
  kit-metrics.md / 审核清单.md / 交付前自检清单.md / 对外说法-对比开源.md
```

## 依赖 / 前提

- **Python 3**（Windows；脚本用 `sys.executable` 也可指定任务单里的 `python`）
- **Windows 环境变量 `OPENROUTER_API_KEY`**（judge.py 从 HKLM 环境读）
- 网络：OpenRouter（默认走系统代理）
- 判官模型：`anthropic/claude-sonnet-5.5`（可用 `--model` 换）；执行器：DeepSeek / GPT / Gemini
- 本流水线绑定的宿主版本（截至 2026-12-19）：DSH Desktop 2.0.17 / 内核 0.2.0-rc.2

## 用法（几条常用）

```bash
# 审单（任务单 vs 主人原话）
python scripts/judge.py --stage draft --task task.md --orig orig.txt

# 复核（需要 diff + assert 报告）
python scripts/assert.py --repo <repo> --task task.md            # 出报告 / --start 打基线
python scripts/judge.py --stage review --task task.md --diff d.txt --assert-log assert.log

# 机器门禁
python scripts/assert.py --repo <repo> --task task.md --start    # 基线 tag + 快照
python scripts/assert.py --repo <repo> --task task.md            # 判 VERDICT

# golden 校准
python scripts/judge_golden.py --k 1

# 账本 / 熔断
python scripts/ledger.py
python scripts/round_guard.py --task <tid> --check

# 产物审计
python scripts/flow_check.py --tid <tid>
```

## 退出码

| 脚本 | 0 | 其它 |
|---|---|---|
| judge.py | PASS | 3 = FLAG ｜ 4 = JUDGE_ERROR |
| assert.py | PASS | 1 = FAIL ｜ 2 = PASS_WITH_SKIP |
| round_guard.py | ok | 3 = 轮次超（该拍板）｜ 4 = 花费超 |
| run_with_guard.py | 被执行命令 0 | 125 = 无进展 ｜ 124 = 硬超时 |

## 历史 / 现状

- 最后一次 golden：12/12（Sonnet 5.5，k1 $0.049 / k3 $0.147）；备用判官 GPT 6.2 sol 12/12（k3 $0.049）
- 三轮评审（r3）：8 HIGH / 19 MED / 10 LOW 已修
- 详细记录：`docs/KIT-项目记录.md`

---

## v1.5：大任务（父任务单 + 顺序子任务单）

- `scripts/plan_check.py` —— 拆单机器检查（A 覆盖 / 依赖无环 / allow 子集 / 兄弟 allow 不重叠）
- `scripts/judge.py --stage plan` —— 拆单判官（PLAN_MISSING / PLAN_OVERREACH / PLAN_CONFLICT）
- `scripts/judge_batch.py` —— 大 diff 按文件分批复核（任一批 FLAG 即 FLAG / 任一批 ERROR 即 ERROR）
- `scripts/flow_check.py --parent` —— 父子工件审计
- `docs/任务单模板.md`（大任务模板）· `docs/流水线规则.md` §15
- 不做：并行 / worktree / Team / 自动 DAG

用法：
```
python scripts/plan_check.py --parent <父任务单.md> --children <subtasks目录> --out 03_split.json
python scripts/judge.py --stage plan --task <父任务单.md> --children <subtasks目录>
python scripts/judge_batch.py --task <任务单.md> --diff <full.diff> --assert-log <assert.log> --max-chars 60000
python scripts/flow_check.py --tid <父id> --parent
```
---

## v1.6.1：配置变更回归 + 流水线体检（2026-12-20）

- `tests/` —— 确定性单测（pytest，0 token，秒级）：plan_check / judge.validate / judge_batch / flow_check / assert 辅助
- `scripts/regress.py` —— `--quick`（跑 tests）、`--golden`（跑 golden k3）、`--check-fresh`（prompt_sha / golden_sha 是否与 latest.json 一致）、`--all`
- `hooks/pre-commit` —— 改 `scripts/ docs/流水线规则.md docs/任务单模板.md docs/judge-prompts.md docs/golden/` 时自动跑 quick + check-fresh
  装法：`cp hooks/pre-commit .git/hooks/pre-commit && chmod +x .git/hooks/pre-commit`
- `scripts/pipeline_health.py` —— 确定性体检：ledger / rounds / golden(latest) / kb_log → 指标 + 阈值 → 异常写 `docs/brain-inbox/<date>-intent-health.md`
- golden v2：17 题（draft 5 + review 7 + plan 5）；结果里带 `prompt_sha` / `golden_sha`；写 `docs/golden/latest.json`
- `docs/流程档位表.md` —— 小/大 × 个人/公司的档位选择
---

## 两种 Claude（2026-12-20）

| | 流水线判官 | 聊天里「问一下 Claude」 |
|---|---|---|
| 模型 | `anthropic/claude-sonnet-5.5`（**固定**） | **当下最新/最强**（自动取 OpenRouter created 最新） |
| 换模型 | 月度重审 + golden k3 才能换 | 随问随换（`--model`） |
| 入口 | `judge.py` / `claude_review.py` | `scripts/ask_claude.py` |
| golden / 账本 | 要 | 不要 / 不记 |

```powershell
python scripts/ask_claude.py "问题"
python scripts/ask_claude.py "问题" --model anthropic/claude-opus-5.5
python scripts/ask_claude.py --list
```
---

## v1.7：判官硬规矩清单（2026-12-20）

`docs/judge-rules.md`（HR1..HR7）—— 判官审单时可直接给：

```powershell
python scripts/judge.py --stage draft --task <任务单.md> --orig <原话.txt> --rules docs/judge-rules.md
```
`--rules` 只用于 draft；冲突 → `REQ_CONFLICT`（引用规矩原文）。改清单必须重跑 golden。
---

## v1.8：隔离 / 冻结树哈希 / 上下文包 / 集成判官（2026-12-21）

```powershell
# 1) 执行器隔离
python scripts/isolate.py new --repo <repo> --tid <tid> --dest <副本>
python scripts/isolate.py diff --dir <副本> --out patch.diff
python scripts/isolate.py apply --repo <repo> --patch patch.diff

# 2) 冻结树哈希
python scripts/tree_hash.py --repo <repo> --write tree.txt
python scripts/tree_hash.py --repo <repo> --expect <hash> --head   # commit 后核对

# 3) 上下文包
python scripts/review_pack.py --repo <repo> --task <任务单> --base <tag> \
    --assert-log <assert.log> --out 05_context.md

# 4) 集成判官
python scripts/judge.py --stage integration --task <父任务单> \
    --diff <合并.diff> --assert-log <集成 assert.log> --context 05_context.md
```
---

## golden 最小 smoke（2026-12-21）

- 题集缩为 **8 题**（D1 D2 / R2 R6 / P1 P2 / I1 I4）
- 只在改判官配置时跑 `judge_golden.py --k 1`（~$0.05）；k3 只在发版前或主人点名