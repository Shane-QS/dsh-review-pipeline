"""orig_from_session.py — 把 session 日志里最后一条主人原话原样落盘。

用法：
  python scripts/orig_from_session.py --out 00_orig.txt
  python scripts/orig_from_session.py --out 00_orig.txt --session-file <session.v4.jsonl.zstd>

默认路径：$DSH_HOME/sessions/*/$DSH_SESSION_ID/session.v4.jsonl.zstd
（也兼容目录名去掉 session- 前缀的旧布局）。
只认 type == "user/message" 且 source.kind == "user" 的事件；
找不到日志 / 没有 user 消息 → 非 0 退出并提示用 --session-file，不盲信 env。
"""
import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


def find_session_file(env=None):
    """按 $DSH_SESSION_ID + $DSH_HOME/sessions 找日志；找不到直接报错。"""
    env = os.environ if env is None else env
    sid = str(env.get("DSH_SESSION_ID") or "").strip()
    home = str(env.get("DSH_HOME") or "").strip()
    hint = "；请用 --session-file 显式指定 session.v4.jsonl.zstd"
    if not sid:
        raise SystemExit("[orig_from_session] 环境里没有 DSH_SESSION_ID" + hint)
    if not home:
        raise SystemExit("[orig_from_session] 环境里没有 DSH_HOME" + hint)
    sids = [sid]
    if sid.startswith("session-"):
        sids.append(sid[len("session-"):])
    hits = []
    for s in sids:
        pat = os.path.join(home, "sessions", "*", s, "session.v4.jsonl.zstd")
        hits += glob.glob(pat)
    hits = sorted(set(hits))
    if not hits:
        raise SystemExit(
            f"[orig_from_session] 按 DSH_SESSION_ID={sid} 在 {home}/sessions 下找不到 session.v4.jsonl.zstd{hint}")
    if len(hits) > 1:
        print(f"[orig_from_session] 命中多个日志，取最新: {hits[-1]}", file=sys.stderr)
    return Path(hits[-1] if len(hits) > 1 else hits[0])


def read_log_text(path):
    """解 zstd（zstandard 模块优先，退化到 zstd CLI）；非压缩 jsonl 也兼容。"""
    path = Path(path)
    raw = path.read_bytes()
    if not raw.startswith(b"\x28\xb5\x2f\xfd"):
        return raw.decode("utf-8")
    try:
        import zstandard
    except ImportError:
        zstandard = None
    if zstandard is not None:
        try:
            with path.open("rb") as f, zstandard.ZstdDecompressor().stream_reader(f) as r:
                return r.read().decode("utf-8")
        except (zstandard.ZstdError, OSError, UnicodeDecodeError) as e:
            raise SystemExit(f"[orig_from_session] zstd 解压失败: {e}")
    exe = shutil.which("zstd") or shutil.which("zstd.exe")
    if not exe:
        raise SystemExit("[orig_from_session] 需要 zstandard 模块或 zstd CLI 才能解压日志")
    p = subprocess.run([exe, "-dc", str(path)], check=False, capture_output=True)
    if p.returncode != 0:
        raise SystemExit("[orig_from_session] zstd CLI 解压失败: " +
                         p.stderr.decode("utf-8", errors="replace")[:200])
    return p.stdout.decode("utf-8")


def _message_obj(ev):
    """日志事件里消息体：新布局在 data.message，旧布局直接是 data。"""
    data = ev.get("data")
    if not isinstance(data, dict):
        return {}
    msg = data.get("message")
    return msg if isinstance(msg, dict) else data


def _source_kind(ev):
    src = _message_obj(ev).get("source")
    return src.get("kind") if isinstance(src, dict) else None


def _content_text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for c in content:
            if isinstance(c, dict) and c.get("type") == "text":
                parts.append(str(c.get("text", "")))
            elif isinstance(c, str):
                parts.append(c)
        return "\n".join(parts)
    return str(content or "")


def last_user_text(path):
    """取最后一条 source.kind=="user" 的 user/message 的 text 原文。"""
    text = read_log_text(path)
    found = None
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if not isinstance(ev, dict) or ev.get("type") != "user/message":
            continue
        if _source_kind(ev) != "user":
            continue
        found = _content_text(_message_obj(ev).get("content"))
    if found is None:
        raise SystemExit(
            f"[orig_from_session] {path} 里没有 source.kind==\"user\" 的 user/message；"
            "请确认 --session-file 是对的")
    return found


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, help="主人原话输出文件")
    ap.add_argument("--session-file", default="", help="显式 session.v4.jsonl.zstd 路径")
    a = ap.parse_args(argv)
    path = Path(a.session_file) if a.session_file else find_session_file()
    if not path.is_file():
        raise SystemExit(f"[orig_from_session] 日志文件不存在: {path}；请用 --session-file 指定")
    text = last_user_text(path)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(text.encode("utf-8"))      # 原样落盘，不做换行转换
    print(f"[orig_from_session] {path} -> {out} ({len(text)} chars)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
