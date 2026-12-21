# 调度官 SOP（T-20261221 定，第一个真 pilot 撞出来的）

> 一句话：**先 start 再动手；判官一跑就收账；allow 先对齐；集成前先对父 allow。**

## 0. 开工前（父单）
- [ ] `git status --short` 必须是空（脏了先处理：metrics 三表交给 `sop commit` 的 `commit_ledger` 提交；其它清掉）
- [ ] `python scripts/sop.py orig --workdir W` 写 `00_orig.txt`（主人原话，逐字；也可手写）
- [ ] `kb_lookup.py` 查库 → `00_kb.md`（写父单前必做；不做的话 flow_check 会 FAIL）
- [ ] 写 `01_parent.md`：acceptance A1..An、父 allow、required_new_tests
- [ ] 写子单（`subtasks/<子id>/02_task.md`）：covers / depends_on / allow / required_new_tests
- [ ] 检查 allow：**父 allow 要能盖住所有子单允许的文件**（包括会顺手改的脚本、golden 文件、ledger）
- [ ] `python scripts/sop.py preflight --repo R --workdir W` → 干净树 + `00_orig.txt` / `01_parent.md` / `00_kb.md` + `plan_check.py`（写 `03_split.json`）
- [ ] `python scripts/sop.py plan --workdir W` → 父单审单 `03_parent_draft.json` + 拆单判官 `03_plan_review.json`
- [ ] 在真终端 **用户确认一次**：`python scripts/sop.py confirm --workdir W --text "<主人确认原话>" --challenge <父单 sha 前 6 位>`

## 1. 父单基线
- [ ] `assert.py --repo R --task 01_parent.md --start`（在改任何代码之前；sop 暂无父单 start 子命令）

## 2. 每个子单
- [ ] 写 `01_orig.txt`（子单原话片段）
- [ ] `python scripts/sop.py child-draft --workdir W --child <子id>` → `03_draft.json`
- [ ] `python scripts/sop.py start --repo R --child-dir W\subtasks\<子id>`  ← **必须先于任何改动**
- [ ] 执行器（`cross_session_spawn` 新会话）照 `02_task.md` 改代码（只在 allow 内）并回信
- [ ] `python scripts/sop.py gate --repo R --child-dir W\subtasks\<子id>` → assert + review_pack + 复核（`04_assert.log` / `04_diff.txt` / `05_context.md` / `05_review.json`）
- [ ] 判官 PASS 后：
  - [ ] `python scripts/sop.py commit --repo R --child-dir W\subtasks\<子id>`（allow 内 add/commit + 树哈希核对 + ledger 一起提交）
- [ ] FLAG / assert FAIL → 换模型 Round2（回滚）；JUDGE_ERROR → 停，报人

## 3. 收尾（集成）
- [ ] 父 allow 要包含：**所有子单 allow 的并集 + docs/golden/* + docs/metrics/ledger.jsonl**
- [ ] 如有新增/漏项：改任务单 → `assert.py --task ... --relock` → 重跑 `sop.py preflight` / `sop.py plan` / 重新确认
- [ ] `python scripts/sop.py integrate --repo R --workdir W` → 父 assert + 覆盖表 + 集成判官 + `flow_check.py --parent`
- [ ] `python scripts/sop.py status --workdir W`

## 4. 判官/配置纪律（这几条踩过）
- **判官输出混日志**：`[judge:stage] stop=...` 会先打一行；保存成 JSON 文件时只保留 `{...}` 那个对象（或先重定向到 .txt 再提取）→ 否则 flow_check 判"不是合法 JSON"
- **判官写 ledger / round_guard 写 rounds / kb_lookup 写 kb_log**：这三张 metrics 表已从 assert 的改动统计里剔除（不计越权/行数/密钥扫描），由 `sop.commit_ledger` 有脏就一起提交
- **改判官输入指纹（prompt / judge-rules / 题集）**：必须 `judge_golden.py --k 1`（8 题最小 smoke，主人定）刷新 latest；没过不许手动改 latest
- **golden 掉分**：先判断「判官退化」还是「题有歧义」。**一题只考一类硬伤**；歧义题要修（补 diff 等）再重跑
- **任务单改了**：`--relock`（记原因）+ 必要的话重跑 draft/plan
- **JUDGE_ERROR(exit 4)**：停机报人，不进 Round2、不自动重试

## 5. 还没做成的「办法」（P1/P2 待办）
- ~~`judge.py` 加 `--out <file>`~~（已做：`sop.judge_json` 直接读纯 JSON）
- ~~`assert.py` 容忍 ledger 变化~~（已做：metrics 三表白名单，`commit_ledger` 一起提交）
- SYS_INTEGRATION 加「同时命中多类时优先级」+ golden 题只考一类

## 怎么跑（`scripts/sop.py` 把上面的固定步骤写成代码）

```powershell
python scripts/sop.py orig        --workdir W                 # 从会话写 00_orig.txt
python scripts/sop.py preflight   --repo R --workdir W        # 干净树检查 + plan_check
python scripts/sop.py plan        --workdir W                 # 父单审单 + 拆单判官
python scripts/sop.py confirm     --workdir W --text "..." --challenge <sha6>  # 真终端确认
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
- `sop start` 成功后自动调 `round_guard.py --task <tid> --begin`，并写 ledger：`kind="executor", stage="start", task=<tid>, model=$DSH_EXECUTOR_MODEL`（缺省值以 `scripts/sop.py` 的 `EXECUTOR_MODEL_DEFAULT` 为准）。
- `assert.py` 的 state 移出仓库：`DSH_STATE_DIR` 或 `%LOCALAPPDATA%\dsh-review-pipeline\assert_state\<repo-name>-<hash>\<tid>.json`（执行器在仓库里找不到/删不掉门禁 state）；新路径找不到时回退旧路径 `<repo>/_probe/assert_state/<repo-name>-<hash>/<tid>.json`（迁移契约 §27）。
- `sop gate` 遇到 assert FAIL（非 PASS 或 rc!=0）时自动 `round_guard.py --task <tid> --bump`，打印“进入 Round2：换模型 + 失败日志 + 回滚基线”，并在 `.sop/state.jsonl` 记一条 `round`。
- `sop integrate` 生成 context（`integration/05_coverage.md`）时，除覆盖表外追加 `00_orig.txt`（如有）与 W 下 `*.md` 交付物（`00_kb.md`、`sched_errors.md` 等，排除 `01_parent.md`）的内容；`review_pack.py` 同样追加 `00_orig.txt`（如有）。这些是附加上下文；`--orig` 的主输入分工不变：draft 必需（原话进 prompt）；plan 也传 `--orig` 但只用于 `_inputs.orig_sha` 指纹，原话不进 plan 的 prompt；review/integration 不传 `--orig`。
## 25. golden 最小 smoke（2026-12-21 主人定）

- goldset = **8 题**：D1 D2（审单）· R2 R6（复核）· P1 P2（拆单）· I1 I4（集成）——每个判官 1 PASS + 1 FLAG
- 只在改判官配置（prompt / judge-rules / 换模型）时跑：`python scripts/judge_golden.py --k 1`（约 $0.05）
- **k3 不再默认跑**：只在发版前或主人点名时
- 其余历史题不再维护
### 两道硬闸（2026-12-21 写进代码）

- **用户确认**：`python scripts/sop.py confirm --workdir W --text "主人确认的原话" --challenge <父单 sha 前 6 位>` → 写 `W\01_confirm.txt`
  `start / gate / commit / integrate` 都先查这个文件；没有（或空）→ 拒绝，提示先让主人确认
- **先 start 再改代码**：`gate / commit` 检查 `refs/tags/dsh/<子单id>-before` 是否存在（`assert --start` 建的）；没有 → 拒绝

## 27. 迁移契约（2026-12-21，A2）

凡改动**路径 / 存储位置 / 文件名 / 数据格式或字段**（例：assert state 从仓库内移到仓库外、换 state 目录、改 JSON 字段名）：

- 任务单的**验收必须写明「迁移」或「兼容回退」**；没写视为任务单不完整，审单应打回。
- **执行器负责实现迁移/兼容**：新路径为默认，旧路径/旧格式必须仍能读（新路径找不到就回退旧路径），旧调用方不失效；不许只写新路径、把旧数据丢在原地。
- **验证必须有一条测试**覆盖旧路径/旧格式的读取（迁移前后都能跑通）。

## 28. 调度边界清单（T-20261221-13，2026-12-21）

### 28.1 调度官能碰什么（A1）
- 调度官只写/改任务单与工件（`.dsh-work/<tid>/` 下的 txt/md/json、`01_confirm.txt`）、调脚本（sop / judge / assert / kb_lookup / flow_check）、读结果、提交。
- 仓库内容与数据文件（源码、测试、docs、`docs/metrics/backlog.json` 等）交执行器改；调度不亲手改被审代码。
- 工具自己写的 metrics（`docs/metrics/ledger.jsonl` / `rounds.json` / `kb_log.jsonl`）不算越权。

### 28.2 Round 定义 + 执行器模型（A3）
- **一次 fail = 一轮**：assert FAIL / PASS_WITH_SKIP 或复核判官 FLAG 都算；**同模型返工也算一轮**；上限 **2 轮**（超了熔断报主人）。
- 执行器：**Round1 = `cross_session_spawn` 执行器子会话**；**Round2 = codex GPT 6.1 Terra**；`claude -p` 只用于咨询，不进流水线、不当执行器。

### 28.3 判官看什么（A4，按判官分列）
- 审单（draft）：原话 + 任务单（必需 `--orig`，原话进 prompt；+ backlog 的 OPEN 项；可选父任务单、硬规则清单）。
- 复核（review）：定稿任务单 + 完整 diff + assert log（可选 `review_pack.py` 上下文包）；**Round2 再加失败日志 + 一句纠偏**。
- 拆单（plan）：父任务单 + 子任务单（也传 `--orig`，但只用于 `_inputs.orig_sha` 指纹；原话不放进 plan 的 prompt）。
- 集成（integration）：父任务单 + 合并 diff + 集成 assert log（可选覆盖表/交接摘要上下文包）。
- **`--orig` 的用法**：`--orig` 在 `draft` 必需（原话进 prompt）；`plan` 也传但只用于 `_inputs.orig_sha` 指纹，原话不进 plan 的 prompt；其余阶段的附加上下文走 `--context`。
- 判官不检索 KB；KB 命中不能当 FLAG 证据。

### 28.4 确认入口（A6）
- 只有主人明确说「确认」，调度才写 `01_confirm.txt`。
- 入口：`sop.py confirm --workdir W --text "<主人确认原话>" --challenge <父单 sha 前 6 位>`（sha256）。
- 改单 / relock 后父单 sha 改变 → 旧确认自动失效，必须重新确认。

### 28.5 完成标准（A7）
父单算完成必须同时满足：**集成 assert PASS + `flow_check --parent` PASS + 本单 claims 全 CLOSED（backlog）+ 复核判官 PASS**；缺一条都不算完成。

### 28.6 isolate 使用时机（A8）
- **用 isolate**：大改（预计 >200 行）/ 动门禁本身（assert / sop / plan_check / flow_check）/ 动判官脚本（judge / 模型配置）→ `isolate.py` 在副本里改，回执 patch。
- **不用 isolate**：其余（≤200 行且不碰门禁/判官）→ 直接主仓，照常 assert / 复核。

### 28.7 kb_lookup（A9）
- 写父任务单 / 拆单前由调度做 `kb_lookup.py`，产出 `00_kb.md`（必须存在且非空）。
- `sop preflight` 缺 `00_kb.md` → **FAIL**；`flow_check --parent` 缺 → **FAIL**（不再只警告）。
- 执行器、判官不查库；KB 只是线索，采纳后写进任务单。

### 28.8 backlog + metrics（A2/A5）
- `docs/metrics/backlog.json`：`[{id,title,status}]`（F1..F10）；CLOSED 才是已解决，其余 OPEN。
- 父单 toml 有 `claims` / `deferred` 时，`plan_check` 要求所有 OPEN 项 ⊆ claims ∪ deferred，否则 problem。
- `assert.py` 白名单三张 metrics 表（从 changed 剔除，不计越权/行数/密钥扫描）；`sop.commit_ledger` 有脏就一起提交。
