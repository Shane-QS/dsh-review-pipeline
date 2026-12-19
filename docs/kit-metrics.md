# KIT 指标与账本（metrics）

## 账本在哪

`docs/metrics/ledger.jsonl` — 一行一条 json：

```json
{"ts":"2026-12-16T19:05:01","kind":"judge","stage":"draft","model":"anthropic/claude-sonnet-5.5","task":"T-20261215-06.md","in_tokens":1100,"out_tokens":335,"cost":0.0046,"verdict":"PASS","code":null}
```

写入口：`scripts/ledger.py` 的 `log()`，由 `judge.py` 每次成功调用后自动写。

## 怎么算 REDO_DRAFT 率

（审单判官 FLAG 的次数 + 主人退回重写的次数）÷ 起草总次数
→ 从 ledger 里 `stage=draft` 的行统计（`verdict=FLAG` 算退回）。
**>20% → 起草模型换 GPT 6.1 Terra。**

## 看汇总

```
python scripts/ledger.py
```

## 还没落地的

- assert.py 还没往 ledger 写（它 0 token，没必要记钱）
- 每日/每任务预算熔断（按 ledger 累计金额封顶）还没做
