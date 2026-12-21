"""orig_from_session.py 的确定性单测（zstd session 日志 → 最后一条 user 原话）。"""
import json
import sys
from pathlib import Path

import zstandard

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import orig_from_session as ofs


def _ev(etype, data, seq):
    return json.dumps({"type": etype, "seq": seq, "time": 0, "data": data},
                      ensure_ascii=False)


def test_orig_from_session_reads_zstd(tmp_path):
    src = tmp_path / "session.v4.jsonl.zstd"
    lines = [
        _ev("user/message", {"content": [{"type": "text", "text": "第一条原话"}],
                             "source": {"kind": "user"}, "role": "user"}, 1),
        _ev("assistant/message", {"content": [{"type": "text", "text": "回复"}],
                                  "source": {"kind": "model"}, "role": "assistant"}, 2),
        _ev("user/message", {"content": [{"type": "text", "text": "最后一条原话\n第二行  \t末尾"}],
                             "source": {"kind": "user"}, "role": "user"}, 3),
        _ev("user/message", {"content": [{"type": "text", "text": "runtime context 不算原话"}],
                             "source": {"kind": "runtime-context"}, "role": "user"}, 4),
    ]
    src.write_bytes(zstandard.ZstdCompressor().compress(("\n".join(lines) + "\n").encode("utf-8")))
    out = tmp_path / "orig.txt"
    rc = ofs.main(["--session-file", str(src), "--out", str(out)])
    assert rc == 0
    assert out.read_bytes().decode("utf-8") == "最后一条原话\n第二行  \t末尾"
