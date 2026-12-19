# Claude 评审（2026-12-16）

> model: anthropic/claude-sonnet-5.5
> usage: {"input_tokens": 33972, "output_tokens": 24015, "cost": 0.308094}

## 结论

流水线骨架（异构、fail-closed、不自动第 3 轮、脚本只做确定性动作）是对的，但**现在还不能当强门禁用**，原因有四类：

1. assert.py 的"全绿"有多条可绕过路径：skip 测试、空测试、rename、`.pyc` 目录、任务单与 state 可被改。
2. `required_new_tests` 为空时 verdict 恒为 `PASS_WITH_SKIP`，Fast-Track 因此永远过不了门禁。
3. 规则文档与脚本互相矛盾，且保险丝（max_turns、120 秒超时、Key 额度）全未落地。judge.py 的 max_tokens 为 128000，timeout 为 900 秒，按文档应为 120 秒。
4. judge.py 的审单环节拿不到独立原话，也不校验枚举白名单，文档里的"JUDGE_ERROR 不烧钱"在脚本里是空头支票。

注：原文没有行号，下面用章节号或函数名定位。

## 问题清单

### HIGH

- **[HIGH] 流水线规则.md §1 vs §5** —— §1 写"JSON 解析失败 = JUDGE_ERROR，不是 FLAG（避免触发 Round2 烧钱）"，§5 写"JSON 解析失败 → 按 FLAG 停机"。两条直接矛盾，按 §5 执行会误进 Round2。 —— 删掉 §5 的 FLAG 说法，统一为 JUDGE_ERROR，并写明"只停机、落盘原始输出、不进 Round2、不自动重试"。

- **[HIGH] scripts/judge.py:main（stage=draft）** —— `user = "【主人原话】\n" + task + "\n\n【任务单】\n" + task`，原话和任务单是**同一个文件**。判官无法发现起草模型改写了原话，DRAFT_MISSING/OVERREACH 只能靠任务单内部不一致才触发。实测 A 能 FLAG 是因为场景刚好造得内部矛盾。 —— 增加 `--orig <原话文件>`，由调度官在收到主人消息时写入，起草模型不得经手。

- **[HIGH] scripts/judge.py:main 尾部** —— 只要 `json.loads` 成功就 `return 0`，不校验：
  - verdict ∈ {PASS,FLAG}；
  - code 是否在对应 stage 的白名单；
  - FLAG 必须带 code；
  - PASS 时 code 必须为 null。

  文档承诺的"白名单外 = JUDGE_ERROR"没有实现。另外 FLAG 与 PASS 同样返回 0。 —— 加 schema 校验：不合法返回 2（JUDGE_ERROR），FLAG 返回 3，原始输出落盘到 `.dsh-work/judge-raw-<ts>.txt`。

- **[HIGH] scripts/judge.py:main（tokens 与超时）** —— 判官只要一个短 JSON，却用 `max_tokens=128000`。Sonnet 在 OpenRouter 上默认带 thinking，单次最坏约 $1.28。同时 `timeout=900`，违反规则 §5 的 120 秒。 —— 判官 `max_tokens` 设为 2k~4k，显式关掉 reasoning 或设预算，timeout 按文档改。若 120 秒对 thinking 不现实，就改文档，不要让文档和脚本各说各的。

- **[HIGH] scripts/assert.py:main 末段** —— `required_new_tests` 为空时写入 `{"skipped": True}`，`skipped = any(...)` 随即命中，**verdict 恒为 PASS_WITH_SKIP（exit 2）**。Fast-Track 单、纯重构单、没有新测试的 bugfix 单都永远过不了门禁。 —— 用 `"na": True` 区分"不适用"和"没跑"，只有 ruff/pytest 没装才算 SKIP。

- **[HIGH] scripts/assert.py:regression + 流水线规则 §4** —— 假绿灯仍可绕过：
  - 给旧测试加 `@pytest.mark.skip` / `xfail` / `pytest.skip()`，增加的是 `+` 行，regression 只看 `-` 行，pytest 仍返回 rc 0；
  - 新测试写成 `def test_x(): pass` 或 `assert True`，同样满足 required_new_tests；
  - regression 只查 `tests` 目录，根目录 `test_*.py`、`conftest.py`、`pytest.ini`、`pyproject.toml` 的 `addopts`/`-k` 都不查。

  —— 解析 pytest 的 skipped/xfailed/deselected 计数，相对基线不得增加；对 required_new_tests 做 AST 检查（必须含 assert/raises）；更强的做法是让新测试在基线代码上必须 FAIL。

- **[HIGH] scripts/assert.py（任务单与状态完整性）** —— 任务单 toml（allow / max_lines / required_new_tests）、`.git/dsh-assert-<id>.json`、`dsh/<id>-before` tag 都没有锁。执行器没有沙箱，能直接改任务单放宽 allow，或清空 state 里的 `collected`。 —— `--start` 时记录任务单 sha256 和 state 的 HMAC/哈希，assert 时校验；任务单放在 repo 与执行器可写路径之外。

- **[HIGH] scripts/assert.py:diff_names** —— `git diff --name-only` 既没加 `-z`，也没设 `-c core.quotepath=false`，中文路径会输出成 `"\344\270..."` 加引号的形式，与 allow 对不上。本仓库文档就是中文名，会误报越权（`status_files` 用了 `-z`，两处不一致）。 —— `diff --name-only -z --no-renames`，并加 `-c core.quotepath=false`。

- **[HIGH] 流水线规则 §1/§7 vs judge-prompts.md** —— §7 允许审单判官对"需求自相矛盾/与既有硬规则冲突"打 FLAG，但审单枚举只有 DRAFT_MISSING/DRAFT_OVERREACH。按白名单，这类 FLAG 会被判成 JUDGE_ERROR，§7 无法运行。 —— 增加审单枚举 `REQ_CONFLICT`，或明确这两种情形由哪个 code 承载。

- **[HIGH] 流水线规则 §5 全部三条 + §6** —— max_turns=15、硬超时、Key 额度全部"未落地"，而 Round1/Round2 的执行器（dsh / `codex exec`）目前直接裸跑，没有任何包装。codex exec 本身没有 max_turns。 —— 在写出包装脚本之前，不要宣称"三道保险丝已定"。最低限度：外层 `subprocess` 超时、按任务累计花费上限、计数持久化。

- **[HIGH] 流水线规则 §2 vs §4 vs assert.py** —— Fast-Track 的相关规则互相冲突，脚本也没有实现：
  - 条件是"单文件"，但 §4 要求新功能带测试，补测试就是第 2 个文件，事后校验"只 1 个文件"会误升级；
  - Fast-Track 条件没排除"新功能"，可借 <20 行绕过 §4 的强制测试；
  - 开头强调 `<20`，事后校验却写 `≤20`；
  - "同一文件同一任务每天 2 次"里的"任务"无法定义，拆成多个 19 行单即可绕过；
  - 限次、`--numstat` 事后校验和自动升级没有任何脚本实现，全靠调度官自觉。

  —— 在 assert.py 加 `--fast` 模式：单一代码文件加其对应测试文件，限制行数；用 state 文件记录当日同文件累计行数，超过阈值强制升级；`<20` 全文统一。

### MED

- **[MED] scripts/assert.py:SECRET_RE / 输出** —— `leaks` 把命中的疑似密钥原文截 160 字符写进 stdout 和 `--log`，而 log 会原样喂给 Round2（另一家模型）和评审包。扫出泄漏反而制造了二次泄漏。另外正则只覆盖 `sk-` 和 `api_key=`，漏了 `ghp_`/`AKIA`/`-----BEGIN PRIVATE KEY`/`password=`/`token=`。 —— 命中内容打码（只留前 4 位和长度），并扩充规则。

- **[MED] scripts/assert.py:diff_names** —— `diff.renames` 默认开启，把越权文件重命名成 allow 内的名字，`--name-only` 只显示新名，旧文件的删除不可见（`status_files` 对 R 条目也跳过旧路径）。 —— 加 `--no-renames`，同时把 R/C 条目的旧路径纳入 changed。

- **[MED] scripts/assert.py:JUNK 过滤** —— `any(x in p for x in JUNK)` 是子串匹配，放进 `x/__pycache__/evil.py` 的文件不计越权、不扫密钥、不算行数。 —— 只对未被追踪且命中 `.pyc` 或精确缓存目录的路径过滤，不要用子串；其余按 `git check-ignore` 判断。

- **[MED] scripts/assert.py:ruff** —— `ruff check .` 要求全仓 0 告警，而文档说的是"无新增"。存量仓库永远 FAIL，调度官最终会绕开这一项。 —— 对比基线的告警集合（`--output-format json` 做差集），只对新增告警 FAIL。

- **[MED] scripts/assert.py:--start / 回滚** —— 脚本没有 rollback 子命令，`reset --hard` + `clean -fd`（项目记录里强调必须配套）全靠手敲。重做同一任务 id 时 tag 已存在会直接 return 1，没有 `--reset`。若 repo 里未提交的任务单文件让树不干净，也会拒绝开工。 —— 增加 `--rollback`（带 `clean -n` 预览和确认），以及 `--reset-state`。

- **[MED] 缺失：复核判官的 diff 来源** —— 没有任何脚本导出 diff。普通 `git diff` 看不到 untracked 的新测试文件，而 §4 强调复核先看新增测试，这恰好是最关键的部分。 —— assert.py 增加 `--emit-diff <path>`（内部 `git add -N .` 后 `git diff <base>`），judge.py 直接接收它。同时给 diff 与 assert 报告绑定同一个哈希，避免 assert 通过后代码又被改。

- **[MED] scripts/judge.py:围栏与大 diff** —— 用固定的三反引号围栏，diff 里出现 ``` 就能逃逸，prompt injection 防护因此形同虚设。脚本也没有实现 §1.1 的 60k 字符上限和分批。分批后多批结果如何合并（任一 FLAG 即 FLAG？）文档也没定。 —— 用随机分隔符（如 `<<<DIFF-{uuid}>>>`）；实现按文件分批；写明合并规则。

- **[MED] judge.py 输出 / 解析** —— 模型返回带 ```json 围栏的情况很常见（项目记录里已记录 claude -p 会这样），目前直接被判 PARSE_FAIL，无谓停机。 —— 解析前只剥一层围栏，不要做宽松修复。

- **[MED] 流水线规则 §1 vs §8** —— 复核判官 schema 用 `note`，审单用 `advice`，§8 却说"⑦ 复核 `advice` 里写建议重写"，§1 里 `note` 与 `advice` 混用，示例 JSON 缺 SECRET_LEAK/advice。 —— 统一为 `advice`（数组），并更新 judge.py 里的 SYS_REVIEW 和 schema。

- **[MED] 流水线规则 §8 成本论证** —— "重写 ≈ 修一轮的钱"不成立。重写 Terra $0.055，之后还要复核 $0.022，合计约 $0.077；在原基础上修一轮是 1214 $0.0075 + 复核 $0.022 ≈ $0.03，重写大约贵 2.5 倍。 —— 按同口径（都含复核）重算；最好把这条当"贵但换来长期维护成本"的论证，而不是说便宜。

- **[MED] 总览 §5 / §6 数字不一致** —— "$0.90 vs +$0.165 倒亏 18 单"：0.90/0.165≈5.5，不是 18；用 Terra $0.055 约 16。另外 §6 说 Round2 重写"+$0.02"，规则 §8 却写 $0.055，且两处都没算 Round2 之后再跑一次复核。 —— 统一一张成本表，所有引用都指向它。

- **[MED] 总览 §3 选型依据迁移失真** —— 用"Claude Code 修 bug 成功率"（Zenodo）来论证"判官判断准确率"，是两种能力。表里 Sonnet 简单 bug 35/45 反而低于 Haiku 40/45，总体 49 < Haiku 52，数据并不支持"提档到 Sonnet"。 —— 要么承认选型依据主要是经验判断，要么用自己的判官校准集做 A/B（见下一条）。

- **[MED] 缺失：判官校准集** —— 判官 prompt 强调"PASS 即最高质量"，实测各分支只有 n=1，没有已知 FLAG 样例的回归集，没法发现判官过度放行（假阴性）。 —— 建立 10~20 个 golden case（缺需求、删 assert、越权、泄密、干净通过），改 prompt 或换模型后必须重跑。

- **[MED] 总览 §1 流程图** —— 没画 ⑦ FLAG 之后的分支（Round1 PASS → ⑦ FLAG 是否进 Round2？Round2 后 ⑦ FLAG 是否熔断？），只在旧项目记录里有一句。规则 §1 隐含"进 Round2"。 —— 补进图和规则，并实测一次。

- **[MED] 流水线规则 §5 Key 额度** —— 为了通过 Astra 的 $13.52 预检，把所有路径共用的 Key 上限抬到 ≥$20，失控时最多烧 $20，保险丝形同虚设。当前账户余额 15.96 也低于该值。 —— 把"Astra 用单独 Key"改成必须；日常 Key 额度设低（如 $5），Astra 单独设额度。

- **[MED] 流水线规则 §5 120 秒超时** —— 对一次 agent 执行（15 轮工具调用）不现实，对判官 + thinking 也偏紧。 —— 分开定义：判官单次调用超时、执行器整轮总超时、单步超时。

- **[MED] 缺失：成本/账本落地** —— `docs/kit-metrics.md`、关口账本、人工确认记录、每任务累计花费，没有一个脚本写入。REDO_DRAFT 率因此无法自动统计，也没有每日预算熔断。 —— judge.py / assert.py 追加写 `.dsh-work/ledger.jsonl`（时间、阶段、模型、tokens、cost、verdict），按累计金额设熔断。

- **[MED] scripts/model_review.py** —— 基线固定为 2026-12-15，一次价格变动之后每月都会重复报警。另外没有任何通知通道，计划任务不带 `--write` 就没有存档。`float(p.get("prompt",0))` 遇到 `"-1"` 或 None 会抛异常。 —— 增加 `--accept` 更新基线、计划任务固定带 `--write` 并推送通知、价格字段做容错。

- **[MED] 缺失：非 Python 仓库** —— 总览把流水线当通用方案，但门禁只支持 pytest/ruff。 —— 在规则里写明适用范围，或把测试/lint 命令放进任务单 toml 的配置里。

### LOW

- **[LOW] scripts/assert.py:SECRET_RE** —— 第一段不是 raw 字符串，含 `\-`，Python 3.12 会报 SyntaxWarning。`added_lines` 里有一个空循环（`pass`），是死代码。

- **[LOW] scripts/assert.py:--json** —— `--start`、基线缺失、任务单无 toml 块这些路径仍打印文本到 stdout，违反"`--json` 只输出 JSON"。

- **[LOW] scripts/assert.py:allow 匹配** —— 只支持精确文件名，不支持目录或 glob，也没处理 Windows 大小写。新增模块的任务单要逐个列文件。

- **[LOW] scripts/assert.py:max_lines** —— 对已经超过上限的老文件，任何小改都会 FAIL，缺少"仅检查新增行"的选项。

- **[LOW] 并发** —— 同一仓库同时跑两个任务，工作区干净检查和 tag 没有互斥。

- **[LOW] 任务单模板** —— 示例 id 和 required_new_tests 是预填值，复制后忘改会静默绑定错误对象；模板里"新增验收测试"栏是正文，toml 里的才是机器读的，两处可能不一致。 —— 提交前让 assert 校验正文里的测试名与 toml 一致。

- **[LOW] 流水线规则 §1** —— 标题仍写"3 个枚举"，正文已有第 4 个；`OUT_OF_SCOPE` 里"未要求的无关大改"是主观条款，会重新引入挑刺口子；REDO_DRAFT 作为动作名没有定义。

- **[LOW] 流水线规则 §8** —— 800 行"离 1000 硬上限 <20%"应为 ≤20%。

- **[LOW] scripts/claude_review.py** —— 默认评审包含持续增长的 `KIT-项目记录.md`，输入会逐月膨胀；外发前没有 secret 扫描；timeout 1800 秒；默认 128000 单次最坏约 $1.28；重试会整包重发。

- **[LOW] docs/KIT-项目记录.md** —— 旧段落里的 `1017`、Round2"通道未解决"、"Key 限 $5"、"ruff SKIP 不影响 PASS"等都已过时，却没有标注"已被取代"，新人读会照着旧的做。

- **[LOW] model_review.py** —— 写出的 markdown 表没有表头，Luna 在 BASELINE 里但不在 ROUTES 里。

## 做对了的3件事

1. **基线用 tag/HEAD 而不是工作区状态，且 fail-closed**：allow 为空即 FAIL、SKIP 单独成 exit 2、工作区不干净拒绝开工、tag 已存在报错、required_new_tests 要求精确 nodeid 且不在基线里。这直接堵死了"commit 一下就绕过"这类常见洞。
2. **判官权限收窄 + 解析错误不烧钱的设计思路**：枚举白名单、`note/advice` 不影响 PASS、diff 声明为数据。这些设计思路本身是对的，只差脚本落实（见上面 HIGH）。
3. **分层与止损**：执行器、判官、Round2 异构，不自动第 3 轮，脚本只做确定性动作而判断留给调度官，并且已做了 5 个分支（含 FLAG、熔断、Fast-Track、屎山信号）的实测。
