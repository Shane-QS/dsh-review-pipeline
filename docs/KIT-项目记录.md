# KIT 项目记录（持续追加，防遗忘）

> 规则：**每轮开始先读末尾 3 条**；每轮结束追加一条。不覆盖历史。

---

## 2026-12-11｜阶段：多模型协作流水线（设计阶段）

### 一、这一轮要交付什么

把「**任务单驱动 + 机器断言 + 熔断 + 可回退**」固化成 kit 资产：

| 产物 | 落点 |
|---|---|
| `assert.py` 硬门禁 | `scripts/` |
| 施工表 + 任务单模板 | `docs/` |
| 对外条款（熔断/只拦三类/SKIP≠PASS） | `~/.dsh/AGENTS.md` |
| `.gitignore` 约定（`.dsh-work/*.log` 忽略，任务单和结论进 git） | 根目录 |

### 二、设计核心（2026-12-11 主人给的实际流程，以此为准）

**五步流程**
```
1. 1017 起草（含白名单与验收命令）
2. Claude 审单定稿 → 回一句确认（"改 X、验 Y、不动 Z，对吗？"）
3. 打 Git 检查点 → 【Round 1】1017 动手改代码
4. assert.py（0 token，拦越权与硬伤）
   ├─ 失败 → 清场回退检查点 → 【Round 2】换 Neon(high) 重写 → 再跑 assert（仍败直接熔断报人工）
   └─ 全绿 ↓
5. Claude 复核（读定稿单 + Diff + 断言日志 → PASS / FLAG）
   ├─ PASS → 收工提交
   └─ FLAG → Round 1 则换 Neon 重走；Round 2 直接熔断报人工
```

**角色（关键：执行器和判官是两回事）**

| 角色 | 谁 | 干什么 |
|---|---|---|
| 起草/执行器 Round 1 | **1017**（DeepSeek V4.1-Flash-1017） | 写任务单、改代码（便宜） |
| 执行器 Round 2 | **Neon(high)**（Gemini 4） | 换模型重写，不是重试同一个 |
| 判官 | **Claude** | 审单定稿 + 复核 PASS/FLAG（贵，但只调用两次） |
| 门禁 | **assert.py** | 0 token，拦越权与硬伤 |

**成本哲学**：便宜模型干活，贵模型把关，机器断言免费兜底。

**必须留的可替换口子**：模型能力会变（Claude → Gemini Carbon → Antigravity 自带 Claude）。
→ `scripts/executors.yml` 用**角色名**（cheap / strong / alternative），换模型只改这个文件。

### 二·补｜Round 2 的通道问题（未解决）

| 通道 | 现状 |
|---|---|
| DSH 内部 | 只有 `llm-deepseek`，无 gemini → 调不到 Neon |
| claude -p | 走 OpenRouter，但只能跑 Claude 模型 |
| agy（Antigravity CLI） | 未装 |

**结论：Round 2「换 Neon」目前没有通道。** 三个选项待主人定：
① 装 agy ② 给 DSH 加 OpenRouter provider ③ 先用另一个 deepseek 模型占位，流程通了再换

### 三、从 TriBody-Agents 抄的三件（bw-20）

| 抄什么 | 补流水线哪个洞 |
|---|---|
| 派单验证链（`done_unverified` → `verified` + 回执 SHA-256） | 断言 PASS ≠ 已验证，人工确认后才算 |
| 关口账本（强制把关 + override 透明记录） | 熔断/放行都要留痕，含谁批的 |
| 工作流访谈协议（动配置前先采访用户） | 任务单里的“用户原话”从哪来 |

### 四、已实测事实（不要重查）

| 项 | 值 |
|---|---|
| claude | 2.1.325（Claude Code），国内订阅封号，只能 OpenRouter 按量 |
| python / pytest / git / node | 3.12.4 / 7.4.4 / 2.56 / 26.13 |
| ruff | **未装**，需 `pip install ruff` |
| dsh provider | 只有 `llm-deepseek`，没有 gemini/openrouter → `workflow.agent({model})` 调不到 Gemini |
| claude -p 输出 | `--output-format json` 返回**外层信封**，模型 JSON 嵌在 `result` 字符串里，可能带 ```json 包裹 → 要两层解析 |
| 越权检查 | 用 `git status --porcelain -uall`（`git diff --name-only` 抓不到新文件，不加 `-uall` 会折叠目录） |
| 回退 | `reset --hard` 不删未追踪文件，必须配 `clean -fd`；先 `-n` 干跑 |
| assert 语言 | **Python 不用 PowerShell**（PS 5.1 无 BOM 读 UTF-8 截断中文、写 BOM 让 Node 的 JSON.parse 失败） |
| purge 状态 | 62/66 补丁 applied，**无备份**。不要 revert；只把 `purge_status` 输出存档 |

**凭据/账号类不能查、只能问主人的**：OpenRouter 的 key 配在哪、额度多少。

### 五、边界（硬约束）

- 试跑项目**不在** `D:/DSH-Kit/` 内（建议 `D:/DSH-Sandbox/`，待主人确认）
- `.dsh-work/` 放 `D:/DSH-Kit/.dsh-work/`（kit 领地）
- `_probe/`、`snapshots/` 不动；`knowledge/`、`src/` 不写
- git 只 `add <具体路径>`，提交前缀 `[kit]`
- 不动 purge 补丁

---

## 设计里还没定的 6 个洞（**动手前必须填**）

| # | 问题 | 我的建议 |
|---|---|---|
| 1 | **流水线怎么触发**：你打一句话就启动？还是手动跑脚本？ | 先做成「我按你的话写任务单 → 跑脚本」，不做自动触发 |
| 2 | **任务单谁写** | **我写**，你审。你说的原话我逐字引用，不改写 |
| 3 | **判官看什么**：整个 diff？还是文件列表 + 任务单？ | 看「任务单原文 + `git status -uall` 的文件列表 + 关键文件前 50 行」——不给全 diff，省 token 且够判"漏没漏"（2026-12-15 修：复核 ⑦ 要看 diff，见 流水线规则.md §1.1） |
| 4 | **"改坏原有功能"怎么机器判** | 只能靠 pytest 全绿 + ruff 无新增告警。**真正的"改坏"判不了**，所以这类归人工/判官 |
| 5 | **回退点谁打**：`dsh/<task>-before` 这个 tag 什么时候打 | assert.py 开工前自动打（`git tag`），失败可回退 |
| 6 | **主窗口和流水线的关系**：我在主窗口同步跑脚本，还是后台跑 | **同步跑**（assert.py 很快），Claude 那步可能 30 秒-2 分钟 |

**我最不确定的是 1 和 3**：1 决定交互形态，3 决定判官准不准。

---

## 2026-12-14｜阶段：OpenRouter 通道验证（已通）

### 已验事实（以本条为准）

| 项 | 结论 |
|---|---|
| OpenRouter 余额 | 充值 5 USD → 已用 0.028，**余 4.97 USD** |
| 直连 API | `POST https://openrouter.ai/api/v1/messages`（Anthropic 协议）可用 |
| 模型 ID | `anthropic/claude-haiku-5.5`（**不能写 `-latest`**，`~` 前缀的 latest 才对；先查 `/api/v1/models`） |
| 直连 usage | 含 `cost`（3.1e-6）、`cache_read_input_tokens`、`cache_creation_input_tokens` |
| `claude -p` 走 OpenRouter | **必须用 `--settings <临时json>`**；只设环境变量无效（settings.json 里的 env 会盖掉） |
| claude -p 信封 | 外层键：`result` `usage` `modelUsage` `total_cost_usd` `duration_ms` `session_id` `is_error` `num_turns` `subtype` `uuid` … |
| 成本 | haiku 一次「只回答一个字」= **0.0026 USD**（含 20973 tokens 的 prompt cache 写入） |

### 一个重要坑

`claude --settings <file>` 里的 `env` 才能覆盖 `~/.claude/settings.json`（CC Switch 的当前配置 = DeepSeek）。
只设 `ANTHROPIC_BASE_URL` 环境变量：**`modelUsage` 还是 `deepseek-flash`**——等于没换模型。

### 判官通道的用法

```
claude.cmd --settings <临时settings.json> -p "<任务>" --output-format json
```
临时 settings.json 的 env：ANTHROPIC_BASE_URL=https://openrouter.ai/api
+ ANTHROPIC_AUTH_TOKEN=<OpenRouter key> + ANTHROPIC_MODEL=anthropic/claude-haiku-5.5
+ 四个 DEFAULT_*_MODEL 都设同一个（否则子任务会掉回 deepseek）

**key 不落盘**：用 tempfile 写，用完删。


---

## 2026-12-15｜模型选型 + 月度重评

- 新文档：`docs/模型选型.md`（各环节用谁 + 价格 + 依据 + 版本号）
- 判官分两档：**审单判官 = Claude Sonnet 5.5**（$2/$10，判错全盘皆错，提一档）；**复核判官 = Claude Haiku 5.5**（$0.1/$0.5，短判断够用）（同日复核后改为 Sonnet 5.5）
- 任务单起草 / Round1 执行器 = DeepSeek V4.1 Flash 1214（$0.15/$0.60）
- Round2 换思路 = GPT 6.1 Terra（$1/$5）或 Gemini 4 Neon（$3/$15）
- 难任务 = GPT 6.3 Astra（$8/$40，Coding/Terminal-Bench #1）；多模态代码 = Claude Opus 5.5
- 月度重评：`scripts/model_review.py`（拉 OpenRouter 价格比基线）→ 计划任务 **DSHKit-ModelReview-Monthly**（每月 1 号 10:00，下次 2027-01-01 10:00）
- 结论："Astra 省 token 单价差不多" 无独立数据支撑；Astra 只用于高风险环节
- 实测环境：DSH 0.2.0-rc.2 / Desktop 2.0.17 / codex 0.177.4 / claude 2.1.325
- 坑：`New-ScheduledTaskTrigger`（含 PS7）没有 -Monthly → 用 `schtasks /sc monthly`，Git Bash 下要 `MSYS_NO_PATHCONV=1 MSYS2_ARG_CONV_EXCL='*'`


---

## 2026-12-15｜环境与通道（补记，之前漏了）

### 已做

| 事 | 结果 |
|---|---|
| npm 全局目录迁到 D 盘 | `D:\npm-global`（全局包）/ `D:\npm-cache`（缓存）；用户 PATH 的 `C:\Users\申奇\AppData\Roaming\npm` → `D:\npm-global`；原 PATH 备份 `docs/_backup/path-before-npm-move.txt` |
| 搬完验证 | `claude` 2.1.325 ✅（`D:\npm-global\claude.cmd`） |
| 装 Codex CLI | 0.177.4 ✅（`D:\npm-global\codex.cmd`）；npm 安装约 40 分钟（网络慢） |
| Codex 配 OpenRouter | `~/.codex/config.toml`：`model_provider="openrouter"`、`base_url=https://openrouter.ai/api/v1`、`wire_api="responses"`、`auth` 用 powershell 读 `$env:OPENROUTER_API_KEY` |
| Codex 实测 | `codex exec --skip-git-repo-check "只回答一个字：好"` → rc 0，输出「好」，tokens 10026，约 $0.01；当时 model=`openai/gpt-6.1-terra` |
| Codex 的 402 坑 | `openai/gpt-6.3-astra` → 402：理论 max cost $13.52（ctx 1.05M×$8 + 128k out×$40）> 余额 $4.97 → 要充到 >$13.52 |
| claude -p 默认仍是 DeepSeek | `~/.claude/settings.json`（CC Switch 的 ClaudeAPI）→ `api.deepseek.com/anthropic`；走 OpenRouter 必须 `--settings` |

### 环境变量刷新教训（踩过的坑）

- 三个 key 在**系统变量（HKLM）**；DSH 进程读不到
- 试过：重启 DSH ×3 ❌ / 广播 WM_SETTINGCHANGE ❌ / 重启 explorer（从旧环境继承）❌
- **结论**：Windows 环境变量是进程继承快照，改注册表不会自动进已有进程；**只有注销/重启系统**才会刷新
- **采用方案 C**：脚本用 `winreg` 从 HKLM 读 key，注入子进程 env（`claude --settings` 的 env、`codex exec` 的 env 都这么干）；不依赖 DSH 进程的环境变量
- 用户若哪天想根治：注销 Windows 一次即可

### 还没定（流水线 6 洞，待主人拍板）

1. 怎么触发（我写任务单→跑脚本？）
2. 任务单谁写（我写你审？）
3. 判官看什么（任务单+文件列表+关键片段，不给全 diff？）
4. “改坏原有功能”怎么机器判（只能 pytest+ruff，语义归判官/人）
5. 回退 tag 谁打（assert.py 开工前自动打？）
6. 同步还是后台跑

**待做**：assert.py + 三条自验 / 任务单模板（含逐字用户原话）/ 施工表 / AGENTS 条款 / 2 文件小项目走全程。

---

## 2026-12-15｜流水线规则 5 条增补（第三方评审）

新文档 `docs/流水线规则.md`：

1. **判官 FLAG 权限锁死 3 枚举**：MISSING_SPEC / REGRESSION / OUT_OF_SCOPE；其余一律 PASS；明文封杀“假想风险”（防御性编程/边缘校验/风格偏好/理论优化）——非阻塞建议只放 note 不影响 PASS
2. **Fast-Track 快车道**：单文件 + 预计 <20 行 + 有明确报错或测试 → 跳过 ② 审单、⑦ 复核（30 秒、<1 美分）；否则 Standard 7 步
3. **Round2 必须带失败日志**：03_spec_final.md + 04_assert.log 最后 50 行 + 指令“若任务单假设与实际源码不符，以源码为准并指出”
4. **新功能必须带验收测试**：任务单强制一栏（tests/ 下新增 1–2 个具体场景）；复核 ⑦ 先看 git diff —— 新增测试写没有/跑没有/旧 assert 有没有被删改
5. **三道硬保险丝**：max_turns=15；外部调用 120 秒硬超时 + JSON 失败落盘停机不静默重试；OpenRouter 单 Key 限 $5

状态：已定，未落地（assert.py 尚无）。

---

## 2026-12-15｜assert.py 第一版 + 任务单模板（已冒烟）

- 新增 **`scripts/assert.py`**：5 检查（越权 allowlist / 行数 ≤1000 / ruff / pytest 全绿 / required_new_tests 存在）+ `--start` 打回退 tag `dsh/<id>-before` + `--json` + `--tail 50`
- 新增 **`docs/任务单模板.md`**：文末 ```toml 块是机器读的（id / allow / required_new_tests / max_lines / difficulty）；原话必须逐字引用
- **冒烟**：`D:/DSH-Sandbox/sandbox-calc`（2 文件：calc.py + tests/test_calc.py）
  - 缺新测试 → `required_new_tests` FAIL ✅
  - 补 `test_add_negative` → **VERDICT PASS** ✅
  - 改 calc.py（越权）→ `out_of_scope` FAIL ✅
  - `--start` → tag `dsh/T-20261215-01-before` ✅
- **现场发现并修**：pytest 的 `__pycache__/*.pyc` 被算成越权 → assert 过滤 `.pyc/__pycache__/.pytest_cache/.ruff_cache`；沙盒加 `.gitignore`
- ruff 没装 → SKIP（不影响 PASS）
- **OpenRouter 充值**：余额 15.96 USD → GPT 6.3 Astra 预检线（>13.52）已过
- 主人已说「6 洞按建议」「动手吧」（解释见对话）；目录/窗口/purge 待写成规则

## 2026-12-15｜6 洞按建议定案 + 需求合理性规则

- **6 洞按建议定**（主人：「按你说的定吧」）→ 见本文件 2026-12-11 那 6 条建议
- 新增 **流水线规则 §7 需求合理性**：审单判官可提 `advice`（非阻塞，最多 2 条，必须带证据）；只有「自相矛盾」「违反硬规则」才 FLAG；**不改主人原话、不替主人做决定**；主人说「照原样」就不再提
- **流水线规则 §8 屎山重写判定**：不进 FLAG、用客观阈值（diff>200 / 文件>800行 / 函数>80行 / 嵌套≥4 / 复制≥3）→ 报你拍板；重写约 $0.055 ≈ 修一轮；不自动重写；任务单加 `budget.max_diff_lines`

---

## 2026-12-15｜Claude Sonnet 5.5 独立评审（已拉回）

- 评审文件：`docs/reviews/claude-review-2026-12-15.md`
- 输入：流水线规则 / 方案总览 / 任务单模板 / assert.py / model_review.py / 项目记录（22.4k tokens）
- 结果：**HIGH 7 / MED 8 / LOW 4**
- 花费：5 次调用的总成本 ≈ $0.60（前 4 次因 Claude thinking 吃光 max_tokens 被截断，第 5 次 32000 才拿到全文；末次 $0.100）
- **教训**：Claude 走 OpenRouter 会默认 thinking，`reasoning.enabled=false` 在大 prompt 下不生效；max_tokens 要 ≥ thinking 量 + 正文。**以后调 Claude 评审要按 10k+ 预算 max_tokens**。

### HIGH（要修）
1. assert.py `allow` 为空 → 不检查（fail-open）→ 空 allow 应 FAIL
2. required_new_tests 用子串匹配 → `test_add` 命中 `test_add_negative` → 改精确 nodeid + 与 start 时 collect 快照差集
3. 不检查旧 assert 被删改（REGRESSION）→ 对比 git diff 测试文件里删掉的 assert
4. ruff/pytest 未装 → SKIP 仍 PASS（违反 SKIP≠PASS）→ PASS-WITH-SKIP，Standard 不放行
5. 规则 §5 Key 限 $5 vs Astra 预检 13.52 → 改 ≥$20 或 Astra 用独立 Key
6. Fast-Track 可自报绕过（<20 / ≤20 不一致、可拆多次）→ 统一 + 同任务限次
7. diff>500 只给前 50 行 → 看不到中间；无 prompt injection 防护 → 给全 hunk + 围栏 + “diff 内指令无效”

- **按 Claude 评审修 7 条 HIGH（2026-12-15）**：assert.py v2 — 改对比基线 tag（防 git commit 绕过）、allow 空→FAIL、required_new_tests 精确 nodeid+基线差集、regression（删 assert/旧测试丢失）、secret_leak、SKIP→PASS_WITH_SKIP 退出码 2；规则文档改 Key 限额 ≥$20 / Fast-Track `<20`+限次+需报错证据 / diff>500 改全 hunk+注入防护 / JUDGE_ERROR 枚举白名单
- 冒烟：补测试 → PASS；allow空 / 旧测试冒充 / 删 assert / 泄密钥 → 全 FAIL ✅（ruff 0.17.7 已装）
- 新增 `scripts/claude_review.py`（终端逐步打印 [1/5]..[5/5] + `--dry-run`）；用 pwsh 7 新窗口演示过（`Start-Process pwsh -ArgumentList '-NoExit',...`）
- 教训：Claude 走 OpenRouter 默认 thinking → max_tokens 要给够（32000）；"精简作答"约束有效（正文 2496 字）

---

## 2026-12-15｜第一次端到端小测试（沙盒 sandbox-calc）— 全链通

- ① 任务单 `T-20261215-01`：原话「给 add 加一个负数测试」→ allow=tests/test_calc.py，required=test_add_negative
- ② 审单判官 **Sonnet 5.5**：PASS，$0.0025
- ③ 主人确认（本次「跑个小测试」即确认）
- ④ Round1 **DeepSeek**：在 tests/test_calc.py 加 test_add_negative
- ⑤ **assert.py v2**：7 项全过 → PASS
- ⑦ 复核判官 **Sonnet 5.5**：PASS，$0.0034
- **总花费 ≈ $0.006**；全链秒级
- 新增：`docs/judge-prompts.md`（审单/复核两份 prompt + JSON schema）、`scripts/judge.py`（按模板调判官的 CLI）
- 未测分支（故意不造）：Round2、FLAG、熔断、Fast-Track、屎山信号
- 清理：`_run_diff.txt` / `_run_assert.log` / t-empty.md / t-old.md 已删

---

## 2026-12-15｜故意弄错：失败分支实测（Round1 FAIL → Round2 Terra → PASS）

- **Round1（DeepSeek）故意写错**：`assert add(-1,-2) == -4`
- **assert.py → FAIL**：`pytest FAIL tests/test_calc.py::test_add_negative`
- **Round2（GPT 6.1 Terra / Codex CLI）** 带失败日志 + 任务单：改成 `== -3`（说“根据源码 add(-1,-2) 是 -3”），tokens 12,225
- assert → **PASS**；复核 Sonnet 5.5 → **PASS**（$0.0033）
- 坑：`codex.cmd` 传多行中文参数会在第一行被截断（只收到「【任务单】」）→ **prompt 要走 stdin**
- **决定（主人）**：不做死板的「全自动编排脚本」——主窗口就是调度官，脚本只做确定性动作（assert / judge / claude_review）
- 清理：_round1_assert.log / _round2_assert.log / _round2_diff.txt 已删

---

## 2026-12-15｜全 5 个分支实测（全通过）

| 测 | 怎么造 | 结果 | 花费 |
|---|---|---|---|
| **A 审单 FLAG** | 任务单漏掉原话里的「sub 正数测试」 | `FLAG / DRAFT_MISSING` ✅ | $0.0029 |
| **B 复核 FLAG** | 任务单写两个测试、required_new_tests 只列一个；Round1 只做一个 → assert PASS，但复核抓到缺 | `FLAG / MISSING_SPEC` ✅ | $0.0034 |
| **C 熔断** | T-04 `max_lines=2`（不可能达标）：Round1 FAIL → Round2 Terra 只压到 11 行 → FAIL → **停，不第 3 轮** ✅ | $0（Terra 那次算少量） |
| **D Fast-Track** | 单文件 4 行 diff、有测试 → **跳过审单/复核**，只跑 assert → PASS | ✅ | $0 |
| **E 屎山信号** | 造 210 行 diff → `[quality] diff_lines 210 > budget 200 → 建议重写`；VERDICT 仍 PASS | ✅ | $0 |

- **新实现**：assert.py 加 `quality_signals`（diff>budget / 文件>800 行 → 提示建议重写，不 FAIL）
- 任务单模板加 `budget = { max_diff_lines = 200 }`（可选）
- 清理：_b_diff.txt / _c_round1.log 已删；沙盒已清回基线

---

## 2026-12-16｜按 Claude 第二轮评审修 HIGH（已回归）

**judge.py**
- `--orig`（主人原话独立文件，起草模型碰不到）——审单必须给，否则 JUDGE_ERROR
- schema 校验：verdict∈{PASS,FLAG}；code 白名单（审单 DRAFT_MISSING/DRAFT_OVERREACH/REQ_CONFLICT；复核 4 类）；FLAG 必带 code、PASS 必 null；非法 → JUDGE_ERROR exit 2；FLAG exit 3
- timeout 120s；max_tokens 4000 + 关 reasoning（不够再升 32000）；剥 ```json 围栏
- 审单枚举加 REQ_CONFLICT；复核 advice 统一为数组

**assert.py**
- required_new_tests 为空 → `na`（不再算 skipped → 不再永远 PASS_WITH_SKIP）
- 必需新测试要过 AST 检查（必须有 assert / raises）
- regression 增强：+ 行的 skip/xfail、pytest skipped 计数比基线多、动 conftest/pytest.ini/pyproject
- **task_sha 锁**：--start 存任务单 sha256 → assert 比对，被改 → FAIL（task_locked）
- diff_names：`-z` + quotepath=false + --no-renames（中文路径）
- --start 存 pytest_counts 基线

**文档**
- §1 vs §5 的 JUDGE_ERROR/FLAG 矛盾 → 统一 JUDGE_ERROR
- Fast-Track：1 个代码文件（+测试文件）、<20、事后校验文本修
- Key 额度：日常 ≤$5，Astra 单独 Key
- §8 成本论证改正（重写 $0.077 vs 修 $0.03，贵 2.5 倍，不是「更便宜」）；总览 18 单→5.5 单

**回归（全过）**：T-06 正常 PASS ｜ 改任务单→task_locked FAIL ｜ skip→regression FAIL ｜ pass 空测试→no_assert FAIL ｜ 无 required→PASS(na) ｜ judge 无--orig→exit2 ｜ --orig 真调 PASS($0.0045) ｜ validate 单测 4/4

**未修**：其余 MED/LOW（SECRET_RE 打码、ruff 差分、ledger、判官校准集…）
- **纠正（同日）**：judge 的 max_tokens 改回 128000、不关 thinking —— 主人指出「上限≠预扣，开小撞上限重试才费钱」；实测 out 335 / $0.0046。
- **教训（Claude 评审）**：外部评审当线索不当结论。r2 的「判官 max_tokens 降 4000 + 关 thinking」被主人当场指出违反成本常识（上限≠预扣），已回退；它给的「Key 抬到 ≥$20」也被下一轮自己否掉。它只看文档、看不到我们的实测；每条要自己验证（我们做到了：回归测试）。

- **复盘（为什么 Claude 说了错话）**：① 评审包没给它「成本口径」（max_tokens 上限≠预扣）和「实测结果」（5 分支已过）→ 它只能凭文档推断；② 我给它的 prompt 写了「严格评审，**只找问题**」→ 它天然会挑刺。**真实判官不同**：枚举锁死（只 4 类硬伤可 FLAG）、其余必须 PASS、advice 非阻塞 → 乱挑刺空间小。仍需防：误 FLAG（多烧一轮）与漏 FLAG（假绿）→ 要 golden set 校准 + 有证据才采信 + 建议先在沙盒验证。

---

## 2026-12-16｜判官 golden set（校准集）已建并跑通

- 新文件：`docs/golden/judge-golden.json`（12 题：审单 5 + 复核 7，含 PASS/FLAG/四类硬伤 + 风格题 + 注入题）
- 新脚本：`scripts/judge_golden.py`（跑题、对比期望、算误 FLAG/漏 FLAG、结果写 `docs/golden/result-YYYY-MM-DD.json`）
- 首跑 **11/12**：D4（REQ_CONFLICT）被判 PASS —— 判官说「删函数+保留功能可以同时做到（内联）」→ **是题有歧义，判官没错** → 把 D4 换成「add(1,2) 必须同时返回 4 和 3」的无歧义冲突题
- 重跑 **12/12**，$0.0309；误 FLAG 无、漏 FLAG 无
- 花费：首跑 $0.0354 + 重跑 $0.0309 ≈ **$0.066**

## 2026-12-16｜复审 MED 三项落地（密钥打码 / ruff 只拦新增 / 账本 ledger）

- **密钥打码**：SECRET_PATTERNS 扩充（sk-/sk-or-v1-/ghp_/AKIA/PRIVATE KEY/api_key|password|token=）→ 命中只留前 4 位+长度（`sk-o***(41)`），不再把原文写进日志/喂给下一家模型（防二次泄漏）
- **ruff 只拦新增**：--start 存 ruff 告警签名（json）→ 之后只拦「新增告警」（`new`），存量不再 FAIL。实测：加 unused import → `F401 new` → FAIL；正常改动 → PASS
- **账本**：`scripts/ledger.py` + `docs/metrics/ledger.jsonl`；judge.py 每次调用记一行（ts/stage/model/task/in/out/cost/verdict/code）；`python scripts/ledger.py` 看汇总（实测 1 条 $0.0048）；`docs/kit-metrics.md` 写清 REDO_DRAFT 算法
- 未做：剩余 MED/LOW（--rollback、--emit-diff、围栏随机化、allow glob、claude_review 包过大…）

- **补记（主人指出）**：调 Claude 要**弹终端窗口让主人看**（之前只做过一次 dry-run 演示，后来 golden/judge 都走 ops_bash 没弹）→ 定为规则：调 Claude（judge / claude_review / golden）用 `Start-Process pwsh` 弹可见窗口跑
- **ruff 比较 set→Counter**：同一文件同文告警出现两条会被 set 合并成一条 → 现在按数量比较，多出来就算新增

## 2026-12-16｜翻知识库找 KIT 可借鉴（主人要求）

- 读 `knowledge/notes/bok/` 28 卡（先关键词热度排序 → 精读 bw-14/12/11/09/01/02/bok-01）
- 产出 **`docs/知识库可借鉴清单.md`**：14 条可借鉴（每条带出处 + 我们现状 + 可以怎么用）
- 最值得马上用：**FAIL_TO_PASS**（新测试必须在基线上失败，bw-14 #6）、**Pass^k**（golden 每题跑 3 次看稳定，bw-14 #4）
- 其余同构确认：验证器独立取证 / Harness 四件套 / 四象限边界 / 决策卡 / 事件溯源 / 合同测试

---

## 2026-12-16｜优化 + 第三轮复审（r3）

- judge.py：diff 围栏改为**随机 marker**（`DIFF-<uuid>`）→ 防围栏逃逸
- golden `--k 3`（Pass^k，每题跑 3 次全对才算）：**12/12 全题 3/3**，36 次调用 **$0.0916** → `docs/golden/result-2026-12-16-k3.json`
- **r3 复审**（终端弹窗跑，按新规则）：**8 HIGH / 19 MED / 10 LOW**，$0.3048 → `docs/reviews/claude-review-2026-12-17-r3.md`
- r3 的 HIGH 集中：保险丝未落地、state 在 .git 可删/tag 可改、judge 缺 diff fail-open、untracked 新文件 diff 看不到、假测试仍可造（assert True）、Fast-Track 无实现、Round2 流程自相矛盾
- 还要修：r3 的 8 条 HIGH

- **改规则（主人）**：终端弹窗乱码（UTF-8 输出 vs 终端 GBK）→ **以后不弹终端，直接 ops_bash 跑**。若将来要弹：先 `chcp 65001` + `[Console]::OutputEncoding=UTF8` 再说
- **自我纠正（主人指出）**：r3 的 8 条 HIGH 里 ~6 条是 r2 就提过、我上轮没做完的（保险丝/Fast-Track 没实现、assert True 假测试仍能过、state 可删、diff 没导出、max_tokens 预检矛盾）。我上轮说『改完 11 条 HIGH』不准确——把『写进文档』当成了『已实施』。

## 2026-12-16｜r3 的 8 条 HIGH 修复 + 回归

- assert.py：**state 外置**（`_probe/assert_state/<repo>/<tid>.json`）+ 没有 state → FAIL（不回退 tag）+ baseline_tag 校验（tag 被改→FAIL）
- assert.py：**assert True 拒绝**（常量断言不算）；**track=fast 硬检**（files≤2、diff<20）；**fail_to_pass** 可选（新测试必须在基线上失败）
- assert.py：**--emit-diff**（`git add -N` 后 diff，含 untracked）；**--reset**（预览+--yes：reset --hard + clean -fd）；**--relock**（改任务单后重新锁 sha）
- judge.py：**缺 --diff / --assert-log → JUDGE_ERROR**（fail-closed）；**402 单独报「额度不足」**
- 新 **round_guard.py**：--begin/--bump/--check/--credits；rounds>2 → exit 3 熔断；spent>cap(默认$1) → exit 4
- 回归：state 删→FAIL ✅｜assert True→FAIL ✅｜track fast PASS ✅｜fail_to_pass→FAIL ✅｜emit-diff ✅｜reset ✅｜round_guard 3 连 bump → exit3 ✅｜judge 缺 diff→exit2 ✅
- **仍未做**：max_turns 自写执行器外无法卡（codex 无参数）；402 分类未实测
- **2026-12-16 主人口径**：① 超时不能一刀切（慢≠卡死）→ 改 run_with_guard.py：无进展 180s 才掐 + 硬上限 1800s 兜底；掐了不动工作区（可接着干，不白花）② Fast-Track「一天2次」限次删掉——单用户不防自己
- **2026-12-16｜读了 brain 线的留言**：13_AI赋能测试 不重复入库；DeepEval 五步 + 测试集三纪律已对照并补进《知识库可借鉴清单》；木森本地资料=语雀本地版(iv-114/iv-111)按卡读；MSAITest 不 clone（不做测试平台）

- **2026-12-16｜主人两条**：① 测试平台**不做**（不是我们的方向：KIT 是"改代码的质量门"，不是测试用例/接口测试平台；木森测试平台文档只当参照）② 用语：**能说中文就说中文**（如 "clone"→"下载一份/复制一份"）；英文术语后面要带中文注释

- **2026-12-16｜验证视频「GPT 6.2 sol 审查性价比」**：golden 12 题 **12/12**（$0.0163，约为 Sonnet 一半）；再跑 --k 3 时遇到 **403「not available in your region」（区域限制）** → 不可靠。结论：暂不换判官（Sonnet 12/12 稳、且与 Round2 GPT 异构）；GPT 6.2 sol 记作候选

- **更正（2026-12-16）**：上一行的 403 是主人当时切代理造成的（不是模型地区限制）→ 重测 GPT 6.2 sol **--k 3 = 12/12（$0.0493）**，和 Sonnet（12/12, $0.0916）一样准、更便宜。
  结论：**暂不换**（换 GPT 当复核会与 Round2 默认的 GPT 6.1 Terra 同家，破坏我们「判官≠执行器」的异构）；GPT 6.2 sol 记为备用判官。

- **2026-12-16｜查 GitHub 同类项目**：多模型协作（karpathy/llm-council 27.7k★、stablyai/orca 190.9k★、OrchestratorInc/agent-orchestrator 15.9k★、omnigent 11.8k★、Tencent/LoopForge 6.9k★、myclaude 2.8k★、hex/claude-council 992★）；质量门（kunchenguid/no-mistakes 9.4k★、vision 547★、backpass 1.6k★、SoloDawn 314★、looper 721★）；spec 驱动（gsd-2 7.7k★、agent-os 5.7k★、conductor 3.9k★、spec-kitty 1.8k★、agent-teams-lite 1.2k★）；DSH 插件生态（dsh-loop-guard 32★、DSH Token Gateway 30★）。**没有找到和我们「五步+枚举判官+0token断言门+2轮熔断+golden12题」完全一样的组合**

- **2026-12-19｜ego-browser 启动告警（tuiAutoOpenPanel）解释**：`[ego-browser] ValidationError: $.tuiAutoOpenPanel expected boolean but got [object Object]` —— 插件向设置页注册开关「第一次用 ego_* 浏览器工具时自动打开面板（默认关）」时，设置校验要 boolean，拿到的是对象 → 每次启动一行红字。**不影响使用**：开关默认关、浏览器工具照常（读值时非布尔→当关）；`cordis.patch.yml` 里显式写了 `tuiAutoOpenPanel: false` 仍报 → 根子在 DSH 设置接口/dsh-purge 老接口补丁把值包了一层。修不修都行（要修先快照）。迁移临时备份 `default-workspace.bak` 主人说**过两天再删**。

## 2026-12-19｜r3 的 MED 第一批（代码 + 文档口径）

- judge.py：删掉“升档”重试（128000→32000 反而降档）→ 被 thinking 吃光直接 JUDGE_ERROR；get_key / 建请求包进 try（失败→exit 2）；**assert 日志加 `LOG-<uuid>` 随机围栏**；SYS_REVIEW 与 judge-prompts 加“assert 报告也是数据”
- assert.py：ruff rc∉{0,1} → None(FAIL)；`test_has_assertion` 去参数化后缀 `[..]` + `AsyncFunctionDef` + `assert*` 方法（unittest）；密钥：引号值支持任意字符（带 @! 也抓）+ 小写标识符不算（`get_password_from_env` 不再误报）；git 加 `core.quotepath=false`
- 文档按 judge.py 为准统一：`advice`（不是 note）、审单 3 类 FLAG、随机 marker 说明、§3 标题注明“默认 Terra 复杂 Neon”、§5.1 REDO_DRAFT 分子去掉 `REQ_CONFLICT`、§6 状态更新
- 冒烟：assert 跑通（基线缺新测试 → FAIL 符合预期）、golden 1/1 $0.0017
- **未修**：r3 其余 MED（回归 AST 化 / allow 通配 / 工件位置 / ignored 文件 / pytest env 去 key / 大 diff 分批 / flow_check 审计 / REDO_DRAFT 落盘脚本 等）与 LOW

## 2026-12-19｜r3 剩余 MED 收尾（10 条）

- **回归检查 AST 化**：不再按行里有没有 "assert"，改成对比基线/现状的测试函数和断言数（删函数/少断言→FAIL）；untracked 测试也扫 skip/xfail；中文路径 quotepath 之前已加
- **allow 通配**：支持目录 `src/` 和 glob `tests/*.py`，不分大小写；toml 类型校验（allow/required/max_lines）
- **ignored 文件**：`git ls-files --ignored` 扫被忽略的新文件 → `ignored_files` 告警（不拦；排除 .venv/node_modules 等大目录）
- **env 去 key**：cmd() 跑子进程时把 OPENROUTER_*/ANTHROPIC/OPENAI 的 key 从环境里去掉
- **大 diff**：judge.py `--max-chars 60000`，超了 JUDGE_ERROR 要求分批
- **flow_check.py**：收尾审计（工件在 `D:/DSH-Kit/.dsh-work/<tid>/`：01_orig/02_task/03_draft/04_assert.log/05_review；缺一张就 FAIL；--fast 只查 02+04）
- **REDO_DRAFT**：ledger.py summary 会算并打印（DRAFT_MISSING/OVERREACH ÷ 起草次数）
- **解释器**：任务单 toml 可写 `python = "venv/...python.exe"`，assert 的 pytest 用它
- **工件位置**：定了 `.dsh-work/<tid>/`（repo 外）写进规则 §11
- **Astra**：规则 §11 写明——开工前 `round_guard --credits` 看余额 + `--cap`（默认 $1）
- 验证：allow 三种匹配/拒、env 去 key、AST map、judge 62000 字符 → exit 2、flow_check PASS/FAIL 路径、assert 冒烟无回归
- **2026-12-19｜主人叮嘱（重要）**：以后收到 Claude 评审，**先逐条自己验**（评审只是线索不是结论）；分三类：真问题→修 / 不是问题→记「不修+理由」/ 不确定→问主人。**别把长报告原样倒给主人**（看不懂、太多了）——只给：能不能用 + 要不要拍板。教训来源：max_tokens 128000 被评审说成毛病、照它改小被主人纠正。
- **2026-12-19｜审单 prompt 加“三问”（advice 引导，不拦流程）**：① 真正要解决的问题是什么 ② 有没有更简单/更便宜的做法 ③ 有没有跟规则/代码冲突 → 答不出来 advice=[]；FLAG 仍只有 3 类硬伤。golden 复跑 **12/12**（$0.0322）→ `docs/golden/result-2026-12-19-advice3.json`
- **2026-12-19｜主人指出三问与“禁止以可以更好 FLAG”措辞冲突** → 改成「“可以更好/建议补充/风格偏好/有更简单做法”都**不是硬伤**，不能用来 FLAG；这类想法只能写进 advice（verdict 照样 PASS）」；golden 复跑 12/12（$0.0324）

## 2026-12-19｜用 Opus 5.5 评审判官 prompt → 采纳 12 条

- 花费 \$0.136（输出 6528 tokens）→ 存档 `docs/reviews/opus-prompt-review-2026-12-19.md`
- 采纳：缺输入的硬规则（没给规则时 REQ_CONFLICT 只判原话内部矛盾）/ DRAFT_* 边界（细化不算 overreach）/ 审单也防注入（随机围栏 + 数据非指令）/ code null 写法 / 多类优先级（审单 REQ_CONFLICT>MISSING>OVERREACH；复核 SECRET_LEAK>REGRESSION>MISSING_SPEC>OUT_OF_SCOPE）/ reason 要指证据 / 证据不足→PASS / 复核 advice 也限 2 条 / REGRESSION 三种情形 / OUT_OF_SCOPE 定义 / SECRET_LEAK 不过度 / MISSING_SPEC 含部分实现 / 以原话为准
- **没采纳（改了）**：Opus 说「明显测试假值不算密钥」→ 一跑 golden R5 变成 PASS → 改成「像 key 就 FLAG，别猜真假」（golden 回到 12/12）
- 审单输入也加了随机围栏（ORIG-/TASK-<uuid>）；judge_golden 同步围栏
- golden 复跑：k1 12/12（\$0.0488 → 修后），k3 12/12（\$0.1468）
- 顺带：judge_golden 加 429 退避重试（36 次连打被 OpenRouter 限流）

## 2026-12-19｜r3 的 10 条 LOW（自查后修）

- **退出码撞车**：judge 的 JUDGE_ERROR 从 2 → **4**（assert 的 2 是 PASS_WITH_SKIP，不再混）；文档同步
- **--start 顺序**：改成 先跑基线（collect+pytest）→ 再打 tag → 再写 state；写 state 失败会删 tag（不留孤儿）；基线已有失败会在输出里提示
- **id 清洗**：任务单 id 只许 `[A-Za-z0-9_.-]+`，防止 `../` 捣乱
- **collect_tests**：过滤 pytest 的 summary 行（“12 tests collected in 0.03s”），不再混进来
- **added_lines 死循环**：删掉
- **advice 校验**：必须是字符串数组；超过 2 条截断。claude_review 默认不再带 KIT-项目记录，发之前先扫密钥（sk-/ghp_/AKIA/私钥）
- **golden**：用 uuid 随机围栏（和线上同一路径）；改完复跑 k1 = 12/12（\$0.049）
- **model_review**：报告表格补表头
- **ledger**：summary 加“按任务汇总花费”
- **没动**：并发任务锁（单人用，不做）；model_review 的 context 长度对比（无基线数据）；LOW#6 ledger import（ledger.py 已存在）

## 2026-12-19｜热插拔实测（成功）

- 装了 `dsh-cross-session-approval` 0.3.12（npm→desktop profile）→ 重启 DSH → 10 个 cross_session_* 工具出现
- 实测 1（模式）：`cross_session_spawn(agent_preset="minimal")` → 极简会话答「水的化学式是 H₂O」→ 回信到本窗口 ✅
- 实测 2（热插拔）：写了个测试 bundle `_probe/hotswap-ping`（注册工具 hotswap_ping）→ 让 **创造模式(cordis)** 会话用 `plugin_manager install_bundle` 装 → 返回 application=applied → **不重启**，我工具列表立刻出现 hotswap_ping → 调用返回 pong ✅ → `remove_bundle` → application=applied → 工具消失 ✅
- 注意：pnpm 装/卸各花约 4 分钟（卡在 `@dsh-ops/bash-win32-x64` 下载重试，网络慢，不是插件问题）
- 结论：**模式随时调 = 已实现；热插拔（用创造模式的 plugin_manager）= 已实现**；标准窗口没 plugin_manager，装插件要重启
- 测试会话已归档，测试 bundle 已删
