# -*- coding: utf-8 -*-
"""ask_claude.py — 聊天里「问一下 Claude」的一次性咨询（不走流水线）。

用法：
  python scripts/ask_claude.py "问题"
  python scripts/ask_claude.py "问题" --model anthropic/claude-opus-5.5
  python scripts/ask_claude.py "问题" --context 文件1 --context 文件2
  python scripts/ask_claude.py --list              # 看当下 Claude 模型（新→旧）

两件事分清（2026-12-20 主人定）：
  - 流水线判官 = judge.py / claude_review.py → 固定 anthropic/claude-sonnet-5.5（月审+golden 才换）
  - 聊天里「问一下 Claude」= 本脚本 → 默认当下最新/最强 Claude；一次性、不进流水线、不用 golden、不记账

Key：HKLM\\...\\Environment 的 OPENROUTER_API_KEY；走 OpenRouter /api/v1/messages（Anthropic 兼容）。
"""
import argparse
import json
import sys
import urllib.request
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

MODELS_URL = "https://openrouter.ai/api/v1/models"
MESSAGES_URL = "https://openrouter.ai/api/v1/messages"
DEFAULT_MAX_TOKENS = 64000
DEFAULT_TIMEOUT = 300


def _http_json(req, timeout):
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def list_claude_models(timeout=60):
    req = urllib.request.Request(MODELS_URL, headers={"User-Agent": "dsh-ask-claude"})
    data = _http_json(req, timeout)
    return [m for m in (data.get("data") or [])
            if str(m.get("id", "")).startswith("anthropic/claude-")
            and not str(m.get("id", "")).endswith(":batch")]


def pick_latest(models):
    """按 created 新的在前；返回 model id 列表。"""
    ms = [m for m in models if m.get("id")]
    ms.sort(key=lambda m: (m.get("created") or 0), reverse=True)
    return [m["id"] for m in ms]


def get_key():
    import winreg
    k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                       r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")
    v, _ = winreg.QueryValueEx(k, "OPENROUTER_API_KEY")
    return v


def ask(prompt, model, system=None, max_tokens=DEFAULT_MAX_TOKENS, timeout=DEFAULT_TIMEOUT):
    body = {"model": model, "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": prompt}]}
    if system:
        body["system"] = system
    req = urllib.request.Request(
        MESSAGES_URL, data=json.dumps(body).encode("utf-8"),
        headers={"Authorization": "Bearer " + get_key(), "Content-Type": "application/json",
                 "anthropic-version": "2023-06-01"})
    try:
        d = _http_json(req, timeout)
    except urllib.error.HTTPError as e:
        print("[ask_claude] HTTP %s %s" % (e.code, str(e)[:300]), file=sys.stderr)
        raise SystemExit(1)
    txt = "".join(c.get("text", "") for c in (d.get("content") or [])
                  if c.get("type") == "text")
    u = d.get("usage") or {}
    print("[ask_claude] model=%s out=%s cost=$%s"
          % (model, u.get("output_tokens"), u.get("cost")), file=sys.stderr)
    return txt, d


def main(argv=None):
    ap = argparse.ArgumentParser(description="一次性问 Claude（不进流水线）")
    ap.add_argument("prompt", nargs="?", default="")
    ap.add_argument("--model", default="", help="默认：当下最新 Claude（autodetect）")
    ap.add_argument("--context", action="append", default=[], help="附带的文件（可多次）")
    ap.add_argument("--system", default="")
    ap.add_argument("--max-tokens", type=int, default=DEFAULT_MAX_TOKENS)
    ap.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT)
    ap.add_argument("--list", action="store_true", help="列出 Claude 模型（新→旧）")
    a = ap.parse_args(argv)

    if a.list:
        for mid in pick_latest(list_claude_models())[:30]:
            print(mid)
        return 0

    if not a.prompt:
        ap.print_help()
        return 1

    model = a.model
    if not model:
        try:
            model = pick_latest(list_claude_models())[0]
            print("[ask_claude] 最新 Claude = %s（要指定用 --model）" % model, file=sys.stderr)
        except Exception as e:
            print("[ask_claude] 查最新模型失败：%s" % e, file=sys.stderr)
            model = "anthropic/claude-fable-5.2"

    parts = [a.prompt]
    for f in a.context:
        p = Path(f)
        try:
            parts.append("\n\n===== 文件：%s =====\n%s" % (f, p.read_text(encoding="utf-8")))
        except OSError as e:
            print("[ask_claude] 读不了 %s: %s" % (f, e), file=sys.stderr)
    text, _ = ask("\n".join(parts), model, a.system, a.max_tokens, a.timeout)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
