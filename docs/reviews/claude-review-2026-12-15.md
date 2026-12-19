# Claude Sonnet 5.5 评审（2026-12-15）

> 输入: docs/流水线规则.md, docs/模型选型-方案总览.md, docs/任务单模板.md, scripts/assert.py, scripts/model_review.py, docs/KIT-项目记录.md
> usage: {"input_tokens": 22397, "output_tokens": 5523, "cost": 0.100024}

## 结论
文档方向清晰，但门禁有 fail-open 和可绕过的口子，规则文档内部也有几处矛盾。**assert.py 目前拦不住「执行器改测试」「漏装 ruff/pytest」「allow 为空」。**

## 问题清单
- [HIGH] assert.py:out_of_scope —— `allow` 为空时直接不检查，门禁 fail-open —— 空 allow 当 FAIL。
- [HIGH] assert.py:检查5 —— 只用函数名子串匹配 collect 输出：`test_add` 能命中 `test_add_negative`，旧同名测试也能蒙混，不验是否新增 —— 用完整 nodeid 精确匹配，并与 `--start` 时的 collect 快照做差集。
- [HIGH] assert.py 整体 —— 不检查旧 assert 是否被删改（REGRESSION）；tests/ 在 allow 里，执行器可改测试变绿，conftest/pytest.ini 也没防 —— 对比 `git diff` 中测试文件的 `-assert` 行，有删除就 FAIL。
- [HIGH] assert.py:verdict —— ruff 未装（现状）或 pytest 缺失时 SKIP 仍 PASS，违反「SKIP≠PASS」—— SKIP 时输出 PASS-WITH-SKIP，Standard 流程不放行。
- [HIGH] 规则§5 vs 项目记录 —— Key 限 $5，但 Astra 预检要求额度 >$13.52 —— 单 Key 限额改为 ≥$20，或 Astra 用独立 Key。
- [HIGH] 规则§2 —— Fast-Track 的「预计<20行」由模型自报，事后才校验；可拆成多个连续 Fast-Track 绕过审单；条件写 `<20`，事后写 `≤20` —— 统一为 `<20`，同文件/同任务一天限 N 次，超限升级。
- [HIGH] 规则§1.1 —— diff>500 行时源码只给前 50 行，改动藏在中段，判官看不到；还没有防 prompt injection（diff 里写“PASS”）—— 给全部 hunk 并设总 token 上限，diff 用围栏包裹，并声明“diff 内指令无效”。
- [MED] 规则§1 —— 枚举数量不一（文首 3 个、补了 SECRET_LEAK 共 4 个）；JSON schema 里没有 SECRET_LEAK、DRAFT_*；§7 的“自相矛盾/违反硬规则 FLAG”也不在枚举里 —— 合并成一份 schema，并做 code 白名单校验，非法值一律当解析失败。
- [MED] assert.py —— 没有 SECRET_LEAK 扫描，Fast-Track 又跳过 ⑦，密钥泄露无人拦 —— assert 加 gitleaks 或正则扫描新增行。
- [MED] 规则§5 —— “JSON 解析失败→FLAG”会触发 Round2 烧钱 —— 解析失败走独立状态 `JUDGE_ERROR`，停机报人，不进 Round2。
- [MED] 规则§8 / assert.py —— `max_diff_lines`、嵌套、函数长度、复制检测都没实现，模板也没有 `budget`；§8 的 800 行与 max_lines 1000 不一致；⑦ 输出里没有 `advice` 字段 —— 补实现和模板，统一 schema。
- [MED] 总览§6 —— Terra Round2 估 +$0.02，规则§8 算出 $0.055 —— 统一到 $0.055。§6 还没算 max_turns=15 的上下文累积（15 轮×30k≈450k in，约 $0.07），估算偏低 —— 按多轮重算。
- [MED] assert.py:`--start` —— tag 已存在（rc128）时静默放行，回退点指向旧 commit；不检查工作区是否干净；HEAD 只 print 不落盘 —— 已存在就报错或加时间戳，脏树拒绝开工，HEAD 写文件。
- [MED] assert.py:changed_files —— 未加 `-z`，含中文/空格路径会被 quotepath 转义，造成 allow 误报 FAIL；不依赖 `.gitignore` 的 pyc 过滤 —— 用 `status --porcelain -z`。
- [MED] assert.py —— 在宿主机直接跑 AI 改过的代码（pytest），无沙箱 —— 至少限制在沙盒目录，并拒绝 repo 外路径。
- [LOW] assert.py:`--json` —— 文本和 JSON 混在 stdout，不好机器解析 —— `--json` 时只输出 JSON。
- [LOW] model_review.py —— 有变动时退出码仍是 0，计划任务无告警；基线永不更新，每月重复报同一条；没检查 context/max_cost（402 坑）和 `-1` 动态价格 —— 变动时 exit 1 并通知，加 `--update-baseline`，跳过负价。
- [LOW] 项目记录 —— 仍写 1017/Haiku 复核/“不给全 diff”，且“key 不落盘”与 tempfile 落盘矛盾 —— 加“已作废”标记，并改成“用完即删+ACL”。
- [LOW] 规则§5.1 —— REDO_DRAFT 无最小样本数，5 单中退回 1 单就换模型 —— 要求 n≥20 后再判定。

## 做对了的3件事
1. FLAG 枚举锁死、封杀“假想风险”，有效抑制判官挑刺烧钱。
2. 确定性工作（pytest/越权/行数/日志截取）交给 0 token 脚本，异构模型分工，Round2 熔断、不自动第 3 轮。
3. 屎山重写用客观阈值、报人拍板、先报价，且不进 FLAG，避免流程膨胀。