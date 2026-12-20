# 调度官 SOP（T-20261221 定，第一个真 pilot 撞出来的）

> 一句话：**先 start 再动手；判官一跑就收账；allow 先对齐；集成前先对父 allow。**

## 0. 开工前（父单）
- [ ] `git status --short` 必须是空（脏了先处理：ledger 单独 commit / 其它清掉）
- [ ] 写 `00_orig.txt`（主人原话，逐字）
- [ ] `kb_lookup.py` 查库 → `00_kb.md`（写父单前必做；不做的话 flow_check 会 WARN）
- [ ] 写 `01_parent.md`：acceptance A1..An、父 allow、required_new_tests
- [ ] 写子单（`subtasks/<子id>/02_task.md`）：covers / depends_on / allow / required_new_tests
- [ ] 检查 allow：**父 allow 要能盖住所有子单允许的文件**（包括会顺手改的脚本、golden 文件、ledger）
- [ ] `plan_check.py --parent ... --children "<subtasks>/*/02_task.md" --out 03_split.json`
- [ ] `judge.py --stage draft --task 01_parent.md --orig 00_orig.txt --rules docs/judge-rules.md` → `03_parent_draft.json`
- [ ] `judge.py --stage plan --task 01_parent.md --children ...` → `03_plan_review.json`
- [ ] **用户确认一次**

## 1. 父单基线
- [ ] `assert.py --repo R --task 01_parent.md --start`（在改任何代码之前）

## 2. 每个子单
- [ ] 写 `01_orig.txt`（子单原话片段）
- [ ] `judge.py --stage draft` → `03_draft.json`
- [ ] `assert.py --task <sub.md> --start`  ← **必须先于任何改动**
- [ ] 执行器改代码（只在 allow 内）
- [ ] `assert.py --task <sub.md> --log 04_assert.log --emit-diff 04_diff.txt`
- [ ] `review_pack.py ... --out 05_context.md`
- [ ] `judge.py --stage review --task ... --diff ... --assert-log ... --context ...` → `05_review.json`
- [ ] 判官 PASS 后：
  - [ ] `git add` 只加 allow 内的文件 → commit
  - [ ] `tree_hash.py --repo . --expect <TREE_HASH> --head` 核对
  - [ ] 然后单独 `git add docs/metrics/ledger.jsonl` → commit（ledger 不算子单改动）
- [ ] FLAG / assert FAIL → 换模型 Round2（回滚）；JUDGE_ERROR → 停，报人

## 3. 收尾（集成）
- [ ] 父 allow 要包含：**所有子单 allow 的并集 + docs/golden/* + docs/metrics/ledger.jsonl**
- [ ] 如有新增/漏项：改任务单 → `assert.py --task ... --relock` → 重跑 plan_check
- [ ] `assert.py --task 01_parent.md --log integration/04_assert.log --emit-diff integration/04_diff.txt`
- [ ] 写覆盖表 `integration/05_coverage.md`
- [ ] `judge.py --stage integration --task 01_parent.md --diff ... --assert-log ... --context ...` → `integration/05_review.json`
- [ ] `flow_check.py --tid <parent> --parent --dir <工件目录>`

## 4. 判官/配置纪律（这几条踩过）
- **判官输出混日志**：`[judge:stage] stop=...` 会先打一行；保存成 JSON 文件时只保留 `{...}` 那个对象（或先重定向到 .txt 再提取）→ 否则 flow_check 判"不是合法 JSON"
- **判官写 ledger**：每次 draft/review/integration 调用后，ledger.jsonl 会脏 → 下一 `assert --start` 会被拒 → 当场单独 commit ledger
- **改判官输入指纹（prompt / judge-rules / 题集）**：必须 `judge_golden.py --k 1`（8 题最小 smoke，主人定）刷新 latest；没过不许手动改 latest
- **golden 掉分**：先判断「判官退化」还是「题有歧义」。**一题只考一类硬伤**；歧义题要修（补 diff 等）再重跑
- **任务单改了**：`--relock`（记原因）+ 必要的话重跑 draft/plan
- **JUDGE_ERROR(exit 4)**：停机报人，不进 Round2、不自动重试

## 5. 还没做成的「办法」（P1/P2 待办）
- `judge.py` 加 `--out <file>`：直接写纯 JSON（省掉手动清洗）
- `assert.py` 容忍 ledger 变化（或 ledger 挪出仓库）——现在靠 SOP 手工 commit
- SYS_INTEGRATION 加「同时命中多类时优先级」+ golden 题只考一类

## 怎么跑（`scripts/sop.py` 把上面的固定步骤写成代码）

```powershell
python scripts/sop.py preflight   --repo R --workdir W        # 干净树检查 + plan_check
python scripts/sop.py plan        --workdir W                 # 父单审单 + 拆单判官
python scripts/sop.py child-draft --workdir W --child C       # 子单审单
python scripts/sop.py start       --repo R --child-dir W\subtasks\C   # assert --start
#   （执行器 = cross_session_spawn 新会话，照 02_task.md + allow 改代码，回信）
python scripts/sop.py gate        --repo R --child-dir W\subtasks\C   # assert + review_pack + 复核
python scripts/sop.py commit      --repo R --child-dir W\subtasks\C   # allow 内 add/commit + 树哈希核对 + ledger
python scripts/sop.py integrate   --repo R --workdir W        # 父 assert + 覆盖表 + 集成判官 + flow_check
python scripts/sop.py status      --workdir W
```

脚本干的：判官 JSON 提取（不再把日志混进去）、assert 只认精确 PASS、commit 只加 changed 列表里的文件 + 核对 TREE_HASH + ledger 单独提交、集成自动生成覆盖表。

## 6. 调度 / 执行分离（2026-12-21 定成机制）

**调度官 = 本会话；执行器 = `cross_session_spawn` 开的新会话。两个角色不合并。**

- **调度官不亲手改被审代码**：只写/改任务单、调判官、`sop start`、等执行器回信、`sop gate / commit / integrate`；被审代码只经执行器会话改、经脚本门禁/提交。
- **执行器**（新会话）派活时必须带：子单 `02_task.md` 的绝对路径（+ 同目录 `01_orig.txt`、父单路径）；allow 文件清单；验证命令（`python -m pytest tests -q`）。
- 执行器只照 `02_task.md` 改 allow 内的文件；**不改任务单、不 commit、不跑 gate/judge**；改完跑测试，用 `cross_session_reply` 回信：改了哪些文件 + pytest 结果。
- **执行器回信后调度官才跑 `sop gate`**（assert + review_pack + 复核判官）；FLAG 走 Round2、JUDGE_ERROR 停机报人，规则不变。
- `sop start` 成功后自动调 `round_guard.py --task <tid> --begin`，并写 ledger：`kind="executor", stage="start", task=<tid>, model=$DSH_EXECUTOR_MODEL`（缺省 `deepseek/deepseek-v4.1-flash-1214`）。
- `assert.py` 的 state 移出仓库：`DSH_STATE_DIR` 或 `%LOCALAPPDATA%\dsh-review-pipeline\assert_state\<repo-name>-<hash>\<tid>.json`（执行器在仓库里找不到/删不掉门禁 state）；新路径找不到时回退旧路径 `<repo>/_probe/assert_state/<repo-name>-<hash>/<tid>.json`（迁移契约 §27）。
- `sop gate` 遇到 assert FAIL（非 PASS 或 rc!=0）时自动 `round_guard.py --task <tid> --bump`，打印“进入 Round2：换模型 + 失败日志 + 回滚基线”，并在 `.sop/state.jsonl` 记一条 `round`。
- `sop integrate` 生成 context（`integration/05_coverage.md`）时，除覆盖表外追加 `00_orig.txt`（如有）与 W 下 `*.md` 交付物（`00_kb.md`、`sched_errors.md` 等，排除 `01_parent.md`）的内容；`review_pack.py` 同样追加 `00_orig.txt`（如有）。
## 25. golden 最小 smoke（2026-12-21 主人定）

- goldset = **8 题**：D1 D2（审单）· R2 R6（复核）· P1 P2（拆单）· I1 I4（集成）——每个判官 1 PASS + 1 FLAG
- 只在改判官配置（prompt / judge-rules / 换模型）时跑：`python scripts/judge_golden.py --k 1`（约 $0.05）
- **k3 不再默认跑**：只在发版前或主人点名时
- 其余历史题不再维护
### 两道硬闸（2026-12-21 写进代码）

- **用户确认**：`python scripts/sop.py confirm --workdir W --text "主人确认的原话"` → 写 `W\01_confirm.txt`
  `start / gate / commit / integrate` 都先查这个文件；没有（或空）→ 拒绝，提示先让主人确认
- **先 start 再改代码**：`gate / commit` 检查 `refs/tags/dsh/<子单id>-before` 是否存在（`assert --start` 建的）；没有 → 拒绝

## 27. 迁移契约（2026-12-21，A2）

凡改动**路径 / 存储位置 / 文件名 / 数据格式或字段**（例：assert state 从仓库内移到仓库外、换 state 目录、改 JSON 字段名）：

- 任务单的**验收必须写明「迁移」或「兼容回退」**；没写视为任务单不完整，审单应打回。
- **执行器负责实现迁移/兼容**：新路径为默认，旧路径/旧格式必须仍能读（新路径找不到就回退旧路径），旧调用方不失效；不许只写新路径、把旧数据丢在原地。
- **验证必须有一条测试**覆盖旧路径/旧格式的读取（迁移前后都能跑通）。
