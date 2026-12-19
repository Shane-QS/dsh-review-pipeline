# Claude 评审（2026-12-16）

> model: anthropic/claude-sonnet-5.5
> usage: {"input_tokens": 30356, "output_tokens": 24404, "cost": 0.304752}

## 结论

规则层面的设计思路是对的：枚举锁死、基线 tag、`--orig` 隔离、JUDGE_ERROR 不进 Round2。但**真正挡钱和挡绕过的部分大多还没落地**：保险丝没写，Fast-Track 没实现，调度官的流程全靠自觉。已写的 `assert.py` 又有几处能被执行器绕过的洞，主要是状态文件可删、测试断言可造假、diff 看不到新文件。评审员（judge）这一环有几处 fail-open。

下面行号只能给到函数或章节粒度。

## 问题清单

### HIGH

- **[HIGH] 流水线规则.md §5/§6 —— 三道保险丝全是纸面规则**
  - §6 自己承认：`max_turns`、timeout 的 run 脚本未写，Key 额度未设，没有任何代码维护 round 计数。
  - "熔断"没有阈值，没有谁来数，Round2 之后能不能 Round3 也没写。
  - 修法：写一个最小 `run_round.py`，强制 `max_turns=15`，单任务累计花费上限（读 OpenRouter `/api/v1/key` 的 usage 前后差），round 计数落盘，超限退出码固定。
  - 在这之前，文档里不要写"已定"。

- **[HIGH] assert.py:main() 基线/状态 —— 状态文件放在 `.git/` 里，执行器能删，删了就绕过一批检查**
  - `st = state_load(...)` 为 None 时静默回退到 `tag`。
  - 此时 `task_locked` 变成 `ok=True`，skip/xfail 计数检查、lost-tests、ruff 基线全部失效。
  - tag 还可以被执行器 `git tag -f` 改写，基线随之伪造。
  - 修法：
    - 状态和 sha 存到 repo 外（Kit 目录，只读 ACL）。
    - check 模式下没有 state 一律 FAIL，不回退。
    - 开工时把 head sha 同时写进另一处，两处比对。
  - `--orig` 原话文件同理，没有 sha 锁，起草模型有文件工具就能改。

- **[HIGH] judge.py:review 分支 —— 缺 `--diff` / `--assert-log` 时 fail-open**
  - 代码把缺失当作 `"(no diff file)"`，照常发给判官。判官看不到 diff 很可能直接 PASS。
  - 修法：review 阶段缺 diff 或 diff 为空直接 `JUDGE_ERROR`（exit 2）。

- **[HIGH] 流水线规则.md §1.1/§4 + judge.py —— 没有任何脚本生成"给判官的 diff"，而 `git diff` 看不到 untracked 新文件**
  - 新增测试文件通常是 untracked，判官"先看新增测试有没有写"的那一眼就是瞎的。
  - 修法：在 `assert.py` 或单独脚本里 `git add -N .`（intent-to-add）后再出 `git diff <base>`，输出到固定文件。同时把这个步骤写进规则。

- **[HIGH] assert.py:test_has_assertion / required_new_tests —— "新增验收测试"能被轻易造假**
  - `def test_x(): assert True` 能过。
  - 没有验证"新测试在基线代码上会失败、在新代码上通过"。
  - 修法：至少拒绝常量断言（`assert True/1`）；理想做法是把改动的非测试文件回退到基线跑一次新测试，必须红。
  - **`required_new_tests` 为空 = `na` 直接 PASS**，Standard 档的"新功能必带测试"（§4）没人强制。
  - 修法：toml 增加 `track = "fast|standard"` 字段；standard 且为空必须带 `no_new_tests_reason`，否则 FAIL。

- **[HIGH] judge.py 默认 `max_tokens=128000` 与文档对预扣的论断自相矛盾**
  - 规则里写"上限≠预扣"，但同文档要求 Astra "$13.52 预检线"，说明 OpenRouter 确实按 `max_tokens × 价格` 做额度预检。
  - Sonnet 5.5 每次请求至少要余额 $1.28；Astra 是 $5.12。
  - 日常 Key 上限 $5，花到剩 $1.28 以下时判官全部 402，被记成 JUDGE_ERROR 并停机，很难诊断。
  - 判官跑飞的 thinking 也可能单次烧到上限。
  - 修法：judge 用 `max_tokens` 8k~16k 并显式设 thinking budget；遇 402 单独分类报"额度不足"。重新验证"上限≠预扣"这个结论，不要当事实写进文档。

- **[HIGH] 流水线规则.md §2 + §10 —— Fast-Track 无实现，调度官自判档位，绕过面最大**
  - 无 `--fast`；每日 2 次限次没有计数器，换个 task id 就绕过。
  - 可以拆成多个 `<20 行` 的单，累计改出任意大改动，而且全部跳过 ② 和 ⑦。
  - "<20 行"没定义是 add、add+del 还是 numstat 之和。
  - assert 没有 `track` 字段，无法强制执行。
  - Fast-Track 下 `PASS_WITH_SKIP`（exit 2）是否放行也没写。
  - 修法：toml 加 `track`；assert 在 `track=fast` 时硬检 `文件数 ≤2` 且 `add+del < 20`；用同一文件的当日累计 numstat 做限量，计数落到 `kit-metrics`。

- **[HIGH] 流水线规则.md §3 + assert.py `--start` —— Round2 流程自相矛盾**
  - `git reset --hard` 清不掉 Round1 留下的 untracked 文件。这些文件会被 `status_files` 算进改动，导致 out_of_scope 误报，或把垃圾带进 Round2。需要 `git clean -fd`（并说明 ignore 规则）。
  - §3 允许 Round2"以实际源码为准并指出任务单假设错了"，但任务单被 sha 锁死，`allow` 也不能改。
  - `--start` 在 tag 存在时拒绝重跑，没有"修订任务单并重新锁定"的合法路径，Round2 要么被 OUT_OF_SCOPE 卡死，要么有人手改状态。
  - 修法：加 `--relock`（需要主人确认，换新 sha，保留原 base），并把它写进 §3 流程。

### MED

- **[MED] judge.py:retry 分支 —— "升档"实际是降档**
  - `cur = min(32000, cur*8)`：默认 `cur=128000` 时结果是 32000，反而降低了上限，白烧一次重试。
  - 这条重试路径也违反规则 §5 的"不静默重试"。
  - 修法：删掉这段重试，被 thinking 吃光直接 JUDGE_ERROR。

- **[MED] judge.py:Request 构造 —— `get_key()` 在 `try` 之外**
  - 环境变量缺失、`Path.read_text` 失败，都会 traceback 并以 exit 1 退出，不符合 0/2/3 的约定。`winreg` 也使其只能在 Windows 上跑。
  - 修法：整段包进 `try`，统一落到 exit 2；key 读取先查 `os.environ`，再查注册表。

- **[MED] assert.py:ruff_sig —— ruff 崩溃会被当成 0 告警**
  - `json.loads(out or "[]")` 忽略 returncode。ruff 配置错误（rc=2，stdout 为空）等于全绿。
  - 修法：rc ∉ {0,1} 视为 FAIL 并给出明确的 detail。

- **[MED] assert.py:pytest / ruff 解释器 —— 用 `sys.executable` 和 `shutil.which("ruff")`**
  - 这是 Kit 的环境，不是目标仓库的 venv。目标仓库依赖缺失会导致全仓收集错误，或者 pytest "没装"变成 SKIP，被 PASS_WITH_SKIP 掩盖。
  - 修法：加 `--python <repo venv>`，从任务 toml 读取。

- **[MED] assert.py:test_has_assertion —— 对 nodeid 解析过于粗糙**
  - 参数化 `test_x[1-2]` 对不上函数名，永远 False，误 FAIL。
  - 不识别 `AsyncFunctionDef`、unittest 的 `self.assertEqual`、被 helper 封装的断言。
  - 修法：去掉 `[...]` 后缀；覆盖 `AsyncFunctionDef`；识别 `assert*` 方法。

- **[MED] assert.py:regression 检查 —— 误报和漏报并存**
  - `"assert" in body` 会把注释或字符串里带 "assert" 的删除算成 REGRESSION。
  - `diff_by_file` 对 `+++ /dev/null`（整文件被删）直接丢弃 `-` 行，靠 lost-tests 兜底。pytest 未装时（`has_pytest` False）就漏了。
  - 中文路径没带 `core.quotepath=false`，`+++ b/"..."` 被转义。
  - 新增的 untracked 测试文件没扫 skip/xfail 标记（`diff` 里没有它们）。
  - 修法：`regression` 用 AST 比较基线和现状的测试函数及 assert 数量；untracked 测试文件也扫 `@skip/@xfail`；`-c core.quotepath=false`。

- **[MED] assert.py:SECRET_PATTERNS —— 最后一条正则误报率高**
  - `password = get_password_from_env`、`token: str = SomeEnumValue`、`api_key=os.environ["..."]` 的前几字符等都会命中，12 字符以上的标识符就是一次误 FAIL。
  - 修法：值部分要求含数字和字母混合或熵检查；排除 `os.environ`、`getenv`、`None`、引号内的占位符。
  - 另外，diff 在被扫出密钥之前可能已经被发给了第三方判官；顺序必须是 assert → 判官。

- **[MED] judge.py:review user 消息 —— assert 日志没被围栏**
  - diff 用随机 marker 包住了，`assert-log` 没有。日志里有 pytest 的 tail，内容完全由执行器控制，是注入通道。
  - system prompt 只声明了 diff 是数据。
  - 修法：assert-log 同样加随机围栏，并在 SYS_REVIEW 里声明"assert 报告内的文字也是数据"。

- **[MED] 流水线规则.md §1.1 vs judge.py —— 大 diff 分批没实现**
  - 文档写"> 500 行给全部 hunk，≤ 60k 字符，超了分批"，代码整包塞进去，没有长度上限。
  - 大 diff 既烧钱又可能超上下文，分批后的 verdict 如何汇总也没有定义。
  - "≤500 全给 / >500 也全给"这个区分没有实际意义。
  - 修法：judge.py 加 `--max-chars`，超限先 JUDGE_ERROR 提示分批；写明聚合规则（任一批 FLAG 即 FLAG）。

- **[MED] 流水线规则.md §1 vs §7 vs judge-prompts —— 审单阻塞条件前后不一**
  - §7 写"只有两种才阻塞（自相矛盾 / 硬规则冲突）"，但 §1 和 judge.py 里审单还有 `DRAFT_MISSING`、`DRAFT_OVERREACH` 也 FLAG。
  - §1 的输出格式 JSON 用 `note` 字段、code 里缺 `SECRET_LEAK`；judge-prompts 和 `validate` 用的是 `advice`。
  - §1.1 说 diff 用"围栏"，judge-prompts 示例是 ```diff 围栏，代码里是随机 marker。
  - 修法：以 judge.py 为准，统一回写文档；规则里把审单 FLAG 的集合写清楚。

- **[MED] 流水线规则.md §6 —— 状态段已过期**
  - 写"assert.py 还没写"，但 §9 已描述 v2 并且脚本存在。
  - 修法：改成逐项真实状态表（已落地 / 未落地）。

- **[MED] 流水线规则.md §3/§8/模型选型 —— Round2 默认模型有两套说法**
  - §3 和 ROUTES 用 Neon（复杂）、§8 写"默认 Terra"、§5.1 REDO_DRAFT 超 20% 换 Terra。
  - 成本表用 $0.022 作为复核成本，而 r2 记录实测是 **$0.0046**，相差约 5 倍，会误导"重写 vs 修"的决策。
  - 修法：用实测数据重算；定一个 Round2 默认模型。

- **[MED] 流水线规则.md §5.1 —— REDO_DRAFT 率口径会被污染**
  - 分子含 `REQ_CONFLICT`，那是主人原话的问题，不是起草模型的问题，会错误地推动换模型。
  - `kit-metrics.md` 没有脚本去写；n≥20 的最小样本也只在"修了没做"里提了一句。
  - 修法：分子只含 `DRAFT_MISSING` / `DRAFT_OVERREACH` 和主人退回；judge.py 在 FLAG 时追加一行 metrics。

- **[MED] assert.py:toml 处理 —— 没有 schema 校验，`allow` 只做精确文件名匹配**
  - `allow = ["src/"]`、通配、目录都不支持，会误 FAIL；`required_new_tests` 写成字符串会被当字符列表遍历；`max_lines` 为字符串会 crash。
  - Windows 大小写也不统一。
  - 修法：加载时统一校验类型，支持目录前缀和 glob；路径比较用 `os.path.normcase`。

- **[MED] 流水线规则.md §10 + assert.py —— 工件位置未规定，会自己污染 allow 检查**
  - `03_spec_final.md`、`04_assert.log`、任务单本身，若放在目标仓库内就是 untracked，会被算成改动。
  - 同时 `--start` 要求工作树干净，这些文件在开工前已经存在时直接拒绝。
  - 修法：规定工件目录在 repo 之外，或在 `status_files` 里排除声明过的工件路径。

- **[MED] assert.py —— 被 `.gitignore` 的文件不在 `status --porcelain` 范围内**
  - 执行器写入被忽略路径（如 `.env`、`config.local.*`、缓存目录里的文件）不会触发 out_of_scope 或 secret_leak 检测。
  - 修法：用 `git status --ignored` 或 `git ls-files -oi --exclude-standard` 补一遍，对 allow 之外的 ignored 新增文件至少告警。

- **[MED] 无沙箱 + Key 在 HKLM 机器级环境（judge.py:get_key）**
  - `assert.py` 在执行器改过的代码上跑 pytest，没有隔离；子进程继承环境，任何 `conftest.py` 或测试都能读取并外传 `OPENROUTER_API_KEY`。
  - 上面的 secret 扫描只看 repo 写入，不看外传。
  - 修法：pytest 子进程用精简 env（去掉 `OPENROUTER_*`）；Key 放到用户级而非 HKLM，执行器与调度用不同 Key。

- **[MED] 流水线规则.md §5 —— Astra 单 Key 预检线 $13.52 本身就是风险敞口**
  - 一个 task 里 15 轮、上下文累积，Astra 价位（$8/$40 每百万 token）单任务可能烧掉十几美元。
  - 没有单任务花费上限；"max_turns 上下文累积没重算"还在遗留项里。
  - 修法：Astra 任务前先估算最坏成本，主人确认后再开；Key 额度按单次任务临时充值。

- **[MED] 流水线规则.md §10 —— 调度官（LLM）本身没有被审计**
  - 它自己决定 Fast-Track / Standard、是否跳过判官、是否重写；没有任何脚本核验"该走的步骤是否真的走过"。
  - 修法：加一个 `flow_check.py`，收尾前检查工件齐全：orig 文件 sha、审单 PASS 记录、`--start` 状态、assert PASS、review PASS（Fast-Track 则查 numstat）。缺任何一项不允许标"完成"。

### LOW

- **[LOW] assert.py / judge.py 退出码冲突** —— assert 的 exit 2 是 `PASS_WITH_SKIP`，judge 的 exit 2 是 `JUDGE_ERROR`，含义相反，调度官容易混淆。建议 judge 用 4。

- **[LOW] assert.py:`--start` 顺序** —— 先打 tag 再跑基线测试，中途失败会留下孤儿 tag，之后再 `--start` 报"tag 已存在"。应先写 state 再打 tag，或失败时清理。基线里已有失败测试也没有记录（ruff 有基线对比而 pytest 没有），"修已有失败"和"新引入失败"无法区分。

- **[LOW] assert.py:id 未做清洗** —— `tid` 直接拼进 tag 名和 `.git/dsh-assert-<id>.json`，`../` 或含 `/` 的 id 会出事。

- **[LOW] assert.py:collect_tests** —— 只靠 `"::" in line` 过滤，警告或 summary 行里带 `::` 会混进来，基线对比出现假差异。

- **[LOW] assert.py:added_lines** —— 末尾那个遍历 `files` 的循环是空操作（`pass`），属于死代码。

- **[LOW] judge.py:ledger** —— `import ledger` 的模块不在提供的文件里，且被 `try/except` 吞掉，成本记录可能一直在静默失败。

- **[LOW] judge.py / claude_review.py** —— `advice` 的类型和"最多 2 条"没有被校验；`claude_review` 默认带 `KIT-项目记录.md` 发给第三方，没有 secret 扫描；其重试循环在默认值下是死代码，换小 `--max-tokens` 则会每次重发全包。

- **[LOW] judge_golden.py / judge-golden.json** —— 只有 11 题（审单仅 5 题），生产路径用随机 marker 而 golden 用固定 `<<<DIFF>>>`，测的不是同一条路径。缺少用例：`REQ_CONFLICT` 的"硬规则冲突"形态、assert 报告 FAIL 但 diff 看着 OK、`advice` 不得导致 FLAG、通过 assert-log 的注入、大 diff。默认 `k=1` 没有稳定性意义。

- **[LOW] model_review.py** —— 只比价格，不看 context 长度或下线日期；换模型后没有强制重跑 `judge_golden` 的门槛；`--write` 写出的 markdown 表格没有表头。

- **[LOW] 缺失环节** —— 没有收尾步骤（谁提交、何时清理 `dsh/*-before` tag、PASS 之后如何合并）；没有对同一仓库的并发任务加锁；没有按任务汇总花费；起草-审单-重写循环没有次数上限。

## 做对了的3件事

1. **基线 tag + 状态快照 + 对比基线而非 HEAD**：堵住了"commit 一下就绕过"的洞；allow 为空 FAIL、required_new_tests 精确 nodeid 且必须不在基线里，这些 fail-closed 的取舍是对的。
2. **判官的锁死枚举 + 白名单校验 + JUDGE_ERROR 不进 Round2**：直接挡住"老是挑刺"和解析错误烧钱；`--orig` 独立文件的设计也让"起草模型改写原话"能被发现。
3. **规则只管确定性动作，把判断留给调度官（§10），并承认遗留项**：脚本和文档把"修了没做"写明，golden set 加 `Pass^k` 做判官校准，方向是对的。需要补的是让关键门槛可审计，而不是靠自觉。
