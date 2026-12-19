# -*- coding: utf-8 -*-
"""claude_review.py — 把评审包发给 OpenRouter 上的 Claude，并在终端里逐步打印。

用法：
  python scripts/claude_review.py --dry-run
  python scripts/claude_review.py [--model anthropic/claude-sonnet-5.5] [--max-tokens 128000]
                                  [--files a.md b.py ...] [--out docs/reviews/claude-review-YYYY-MM-DD.md]

步骤以 [1/5]..[5/5] 打在终端上（flush 即时），便于在独立终端窗口里看。
max_tokens 被 thinking 吃光（stop_reason=max_tokens 且没正文）→ 自动翻倍重试（最多到 128000）。
"""
import argparse
import datetime as dt
import json
import re
import sys
import urllib.request
import winreg
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_FILES = ["docs/流水线规则.md", "docs/模型选型-方案总览.md", "docs/任务单模板.md", "docs/judge-prompts.md",
                 "scripts/assert.py", "scripts/judge.py", "scripts/claude_review.py", "scripts/model_review.py"]
SYSMSG = ("你是一位独立的代码/流程评审员。下面是一个叫 DSH-Kit 的「多模型协作流水线」的规则文档、脚本与项目记录。\n"
          "请做严格评审，只找问题：1 文档矛盾/规则漏洞；2 脚本 bug；3 烧钱或被绕过的风险；4 缺失环节。\n"
          "用清单格式输出（每条 [HIGH/MED/LOW] 文件:行 —— 说明 —— 修法），不要客套、不要复述文档。\n"
          "输出格式：## 结论 / ## 问题清单 / ## 做对了的3件事")
MAX_OUT = 128000


def get_key():
    k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                       r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")
    v, _ = winreg.QueryValueEx(k, "OPENROUTER_API_KEY")
    return v


def call(packet, model, max_tokens):
    body = {"model": model, "max_tokens": max_tokens, "system": SYSMSG,
            "messages": [{"role": "user", "content": packet}]}
    req = urllib.request.Request("https://openrouter.ai/api/v1/messages",
        data=json.dumps(body).encode("utf-8"),
        headers={"Authorization": "Bearer " + get_key(), "Content-Type": "application/json",
                 "anthropic-version": "2023-06-01"})
    with urllib.request.urlopen(req, timeout=1800) as r:
        return json.load(r)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--files", nargs="*", default=DEFAULT_FILES)
    ap.add_argument("--model", default="anthropic/claude-sonnet-5.5")
    ap.add_argument("--max-tokens", type=int, default=128000)
    ap.add_argument("--out", default="")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)

    files = []
    for f in a.files:
        p = Path(f)
        if not p.is_absolute():
            p = ROOT / f
        if not p.exists():
            print("[!] 缺文件:", p); return 1
        files.append((f, p.read_text(encoding="utf-8")))

    packet = "".join("\n\n===== FILE: %s =====\n%s" % (n, t) for n, t in files)
    _SEC = re.compile(r"(sk-[A-Za-z0-9_-]{20,}|sk-or-v1-[A-Za-z0-9]{16,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----)")
    if _SEC.search(packet):
        print("[!] 评审包里疑似有密钥（sk-/ghp_/AKIA/private key）→ 先清掉再发"); return 1
    print("[1/5] 读文件: %d 个, %d 字符" % (len(files), len(packet)), flush=True)
    print("[2/5] 输入约 ~%d tokens (chars/2 粗估)" % (len(packet) // 2), flush=True)
    print("[3/5] 模型=%s max_tokens=%d → OpenRouter /api/v1/messages" % (a.model, a.max_tokens), flush=True)

    if a.dry_run:
        print("[4/5] --dry-run：不发请求"); print("[5/5] 完（没花钱）"); return 0

    cur = a.max_tokens
    d = None
    for attempt in range(4):
        try:
            d = call(packet, a.model, cur)
        except Exception as e:
            print("[!] 请求失败:", type(e).__name__, str(e)[:300]); return 1
        txt = "".join(c.get("text", "") for c in d.get("content", []) if c.get("type") == "text")
        stop = d.get("stop_reason")
        if stop == "max_tokens" and cur < MAX_OUT:
            cur = min(MAX_OUT, cur * 2)
            print("[!] stop_reason=max_tokens（thinking 吃光）→ 升到 %d 重试（第 %d 次）" % (cur, attempt + 2), flush=True)
            continue
        break

    blocks = [(c.get("type"), len(c.get("text", "") or c.get("thinking", "") or "")) for c in d.get("content", [])]
    u = d.get("usage", {})
    txt = "".join(c.get("text", "") for c in d.get("content", []) if c.get("type") == "text")
    print("[4/5] 回来: blocks=%s stop_reason=%s | in=%s out=%s cost=$%s"
          % (blocks, d.get("stop_reason"), u.get("input_tokens"), u.get("output_tokens"), u.get("cost")), flush=True)

    out = a.out or ("docs/reviews/claude-review-%s.md" % dt.date.today().isoformat())
    outp = Path(out)
    if not outp.is_absolute():
        outp = ROOT / out
    outp.parent.mkdir(parents=True, exist_ok=True)
    outp.write_text("# Claude 评审（%s）\n\n> model: %s\n> usage: %s\n\n%s\n"
                    % (dt.date.today().isoformat(), a.model,
                       json.dumps({x: u.get(x) for x in ("input_tokens", "output_tokens", "cost")}), txt),
                    encoding="utf-8")
    print("[5/5] 已写入:", outp, flush=True)
    if not txt:
        print("[!] 正文为空 —— max_tokens 已到 %d，还不够 → 拆包分批评" % cur, flush=True)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
