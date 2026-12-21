# -*- coding: utf-8 -*-
"""assert.py — 流水线 0-token 机器门禁（v2, 2026-12-15 按 Claude 评审修）。

用法：
  python assert.py --repo DIR --task task.md             # 检查（对比 state 里存的基线 head；tag 仅兼容）
  python assert.py --repo DIR --task task.md --start      # 开工前：干净树检查 + 存基线 state（tag 可选，仅兼容）
  python assert.py --repo DIR --task task.md --json       # 只输出 JSON（stdout 纯 JSON）

退出码：0 = PASS ｜ 1 = FAIL ｜ 2 = PASS_WITH_SKIP（有 SKIP，门禁不放行）
检查：
  1 out_of_scope  改动文件 ⊆ allow（**allow 为空 = FAIL**，不放行）
                  docs/golden/latest.json 自动放行越权检查，但仍计入 changed/提交
  2 max_lines     改动文件行数两档：软线 1000 只警告；硬线默认 2000（任务单 max_lines 覆盖，200–3000）超才 FAIL
  3 ruff          ruff check（没装 → SKIP）
  4 pytest        全绿
  5 required_new_tests  精确 nodeid + 必须在基线 collect 里**不存在**（真·新增）
  6 regression    测试文件里删 assert/def test_ → FAIL；基线旧测试收集不到 → FAIL
  7 secret_leak   新增行扫到密钥样式 → FAIL
"""
import argparse
import ast
import fnmatch
import hashlib
import json
import os
from collections import Counter
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

JUNK = ("__pycache__/", ".pytest_cache/", ".ruff_cache/", ".cross-session/")

# 流水线工具自己写的 metrics：不算执行器改动（不计越权/行数/密钥扫描）
TOOL_METRICS = ("docs/metrics/ledger.jsonl", "docs/metrics/rounds.json", "docs/metrics/kb_log.jsonl")

# 自动放行越权检查的文件（仍计入 changed / 行数 / 密钥扫描 / 提交）
AUTO_ALLOW = ("docs/golden/latest.json",)

# max_lines 两档：软线只 warning 不 FAIL；硬线超才 FAIL（任务单 max_lines 覆盖硬线，范围 200–3000）
SOFT_MAX_LINES = 1000
HARD_MAX_LINES_DEFAULT = 2000
MAX_LINES_MIN = 200
MAX_LINES_MAX = 3000


def is_tool_metric(p):
    return str(p).replace("\\", "/").lower() in TOOL_METRICS


def is_auto_allowed(p):
    return str(p).replace("\\", "/").lower() in AUTO_ALLOW


PY = sys.executable          # main() 里按任务单 python 字段覆盖
_SENSITIVE_ENV_NAMES = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY")
_BIG_IGNORED = (".venv/", "venv/", "node_modules/", "dist/", "build/", ".mypy_cache/", ".tox/", ".idea/", ".vscode/")


def _clean_env():
    """跑子进程时把我们的 key 从环境里去掉（防执行器写的代码偷 key）。"""
    ev = dict(os.environ)
    for k in list(ev):
        ku = k.upper()
        if ku.startswith("OPENROUTER_") or ku in _SENSITIVE_ENV_NAMES or ku in ("DSH_STATE_DIR", "DSH_LEDGER"):
            ev.pop(k, None)
    return ev


def cmd(args, cwd=None, timeout=300):
    try:
        p = subprocess.run(args, cwd=cwd, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout,
                           env=_clean_env())
        return p.returncode, p.stdout, p.stderr
    except FileNotFoundError:
        return 127, "", "not found: " + str(args[0])
    except subprocess.TimeoutExpired:
        return 124, "", "timeout"


def new_tmpdir(prefix):
    """运行目录 / state 目录下的普通临时目录（继承沙箱授权；不用系统 temp）。"""
    scripts = str(Path(__file__).resolve().parent)
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import sop
    return sop.new_tmpdir(prefix)


def git(repo, *args, timeout=300):
    return cmd(["git", "-c", "core.quotepath=false", "-C", str(repo), *args], timeout=timeout)


def max_lines_tiers(task):
    """返回 (soft, hard)：soft 固定 1000；hard 缺省 2000，任务单 max_lines 覆盖，范围 200–3000。"""
    hard = task.get("max_lines", HARD_MAX_LINES_DEFAULT)
    if isinstance(hard, bool) or not isinstance(hard, int):
        raise TypeError("任务单 toml: max_lines 必须是整数")
    if not (MAX_LINES_MIN <= hard <= MAX_LINES_MAX):
        raise ValueError(f"任务单 toml: max_lines 必须在 {MAX_LINES_MIN}–{MAX_LINES_MAX} 之间，拿到 {hard!r}")
    return SOFT_MAX_LINES, hard


def check_max_lines(file_lines, soft=SOFT_MAX_LINES, hard=HARD_MAX_LINES_DEFAULT):
    """返回 (violating, warnings)：超过 hard → FAIL；仅超过 soft → warning（不 FAIL）。"""
    violating = [{"file": f, "lines": n} for f, n in file_lines.items() if n > hard]
    warnings = [{"file": f, "lines": n} for f, n in file_lines.items() if soft < n <= hard]
    return violating, warnings


def load_task(task_path):
    txt = Path(task_path).read_text(encoding="utf-8")
    m = re.search(r"```toml\s*\n(.*?)```", txt, re.S)
    if not m:
        raise SystemExit("任务单里没有 ```toml 块: " + str(task_path))
    d = tomllib.loads(m.group(1))
    d.setdefault("allow", [])
    d.setdefault("required_new_tests", [])
    d.setdefault("max_lines", HARD_MAX_LINES_DEFAULT)
    d.setdefault("difficulty", "normal")
    d["track"] = str(d.get("track", "standard")).lower()
    if d["track"] not in ("fast", "standard"):
        raise SystemExit("任务单 toml: track 只能是 fast|standard，拿到 %r" % (d["track"],))
    if not isinstance(d.get("allow"), list) or any(not isinstance(x, str) for x in d["allow"]):
        raise SystemExit("任务单 toml: allow 必须是字符串数组")
    if not isinstance(d.get("required_new_tests"), list):
        raise SystemExit("任务单 toml: required_new_tests 必须是数组")
    try:
        max_lines_tiers(d)
    except (TypeError, ValueError) as e:
        raise SystemExit(str(e)) from e
    return d


def allow_match(f, allow):
    """allow 支持：精确文件名 / 目录（结尾 /）/ glob（* ? []）。不分大小写。"""
    f = f.replace("\\", "/").lower()
    for pat in allow:
        p = str(pat).replace("\\", "/").lower()
        if p == f:
            return True
        if p.endswith("/") and f.startswith(p):
            return True
        if any(ch in p for ch in "*?[") and fnmatch.fnmatch(f, p):
            return True
    return False


def out_of_scope_violations(files, allow):
    """越权列表：不在 allow 且不在自动放行清单。文件本身仍留在 changed 里。"""
    return sorted(f for f in files if not allow_match(f, allow) and not is_auto_allowed(f))


def ignored_files(repo):
    """被 .gitignore 忽略的新增文件（排除 JUNK/常见大目录）。"""
    rc, out, _ = cmd(["git", "-C", str(repo), "ls-files", "--others", "--ignored", "--exclude-standard", "-z"])
    out = out or ""
    res = []
    for p in out.split("\0"):
        p = p.replace("\\", "/")
        if not p or p.endswith(".pyc") or any(x in p for x in JUNK):
            continue
        if any(p.startswith(b) or ("/" + b) in ("/" + p) for b in _BIG_IGNORED):
            continue
        res.append(p)
    return sorted(set(res))


def _ignored_volatile(p):
    """跑测试/工具自己会变的缓存和日志：不算越权。"""
    if p.endswith(".pyc") or p.startswith("_probe/"):
        return True
    for d in (*JUNK, ".mypy_cache/", ".tox/"):
        if p.startswith(d) or ("/" + d) in ("/" + p):
            return True
    return False


def ignored_snapshot(repo):
    """被 .gitignore 忽略的文件快照 {path: (size, mtime_ns)}，用于基线对比。"""
    rc, out, _ = cmd(["git", "-C", str(repo), "ls-files", "--others", "--ignored", "--exclude-standard", "-z"])
    res = {}
    for p in (out or "").split("\0"):
        p = p.replace("\\", "/")
        if not p or _ignored_volatile(p):
            continue
        if any(p.startswith(b) or ("/" + b) in ("/" + p) for b in _BIG_IGNORED):
            continue
        try:
            stt = (Path(repo) / p).stat()
            res[p] = (stt.st_size, stt.st_mtime_ns)
        except OSError:
            res[p] = None
    return res


def state_root():
    """state 根目录（repo 外）：DSH_STATE_DIR 或 %LOCALAPPDATA%/dsh-review-pipeline/assert_state"""
    env = (os.environ.get("DSH_STATE_DIR") or "").strip()
    if env:
        return Path(env)
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "dsh-review-pipeline" / "assert_state"


def _state_rel(repo, tid):
    h = hashlib.sha1(str(Path(repo).resolve()).encode("utf-8")).hexdigest()[:8]
    return Path("_probe") / "assert_state" / (Path(repo).name + "-" + h) / (tid + ".json")


def legacy_state_file(repo, tid):
    """旧路径：<repo>/_probe/assert_state/<repo名>-<hash>/<tid>.json
    （老版本把 state 放在流水线仓库 ROOT/_probe 下，故同时兼容 ROOT。）"""
    rel = _state_rel(repo, tid)
    for base in (Path(repo), ROOT):
        p = base / rel
        if p.exists():
            return p
    return Path(repo) / rel


def state_file(repo, tid):
    """state 存在 repo 外（LOCALAPPDATA / DSH_STATE_DIR）—— 执行器删不到。
    新路径找不到时回退旧路径（兼容旧 state，避免 --relock 后失联）。"""
    h = hashlib.sha1(str(Path(repo).resolve()).encode("utf-8")).hexdigest()[:8]
    p = state_root() / (Path(repo).name + "-" + h) / (tid + ".json")
    if p.exists():
        return p
    leg = legacy_state_file(repo, tid)
    return leg if leg.exists() else p


def state_load(repo, tid):
    p = state_file(repo, tid)
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return None
    return None


def task_workdir(task_path):
    """由 task 路径推工件根 W：子单 W/subtasks/<tid>/02_task.md → 上三级；父单 W/01_parent.md → 上一级。"""
    p = Path(task_path).resolve()
    if p.parent.parent.name.lower() == "subtasks":
        return p.parent.parent.parent
    return p.parent


def sync_sop_start(task_path, tid, sha):
    """--relock 后补一条 sop state 的 start 记录，免得调度官手工补。失败返回 False。"""
    import datetime
    try:
        W = task_workdir(task_path)
        p = W / ".sop" / "state.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        rec = {"ts": datetime.datetime.now().isoformat(timespec="seconds"), "cmd": "start",
               "tid": tid, "task_sha": sha, "ok": True, "relock": True}
        with p.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return True
    except OSError as e:
        print("[assert] 同步 sop state 失败:", e)
        return False


def status_files(repo):
    """ porcelain -z，返回 (changed tracked, untracked)。"""
    rc, out, _ = cmd(["git", "-C", str(repo), "status", "--porcelain", "-uall", "-z"])
    ents = out.split("\0")
    changed, untracked = [], []
    i = 0
    while i < len(ents):
        e = ents[i]
        if len(e) < 4:
            i += 1
            continue
        st, p = e[:2], e[3:].replace("\\", "/")
        if st[0] in "RC":
            i += 2
        else:
            i += 1
        if p.endswith(".pyc") or any(x in p for x in JUNK):
            continue
        if st == "??":
            untracked.append(p)
        else:
            changed.append(p)
    return sorted(set(changed)), sorted(set(untracked))


def ruff_sig(r, repo):
    rc, out, err = cmd([r, "check", "--output-format", "json", "."], cwd=str(repo), timeout=120)
    if rc not in (0, 1):
        return None
    try:
        arr = json.loads(out or "[]")
    except Exception:
        return None
    sig = []
    for it in arr:
        try:
            fn = os.path.relpath(str(it.get("filename", "")), str(repo)).replace("\\", "/").lower()
        except Exception:
            fn = str(it.get("filename", "")).lower()
        msg = (it.get("message") or "").replace(chr(10), " ")[:100]
        sig.append("%s|%s|%s" % (fn, it.get("code") or "", msg))
    return sig


def diff_names(repo, base):
    rc, out, _ = git(repo, "-c", "core.quotepath=false", "diff", "--name-only", "-z", "--no-renames", base)
    files = [x.strip().replace("\\", "/") for x in out.split("\0") if x.strip()]
    return [f for f in files if not f.endswith(".pyc") and not any(x in f for x in JUNK)]


def diff_numstat(repo, base):
    rc, out, _ = git(repo, "diff", "--numstat", base)
    add = dele = 0
    for l in out.splitlines():
        p = l.split("\t")
        if len(p) >= 3 and p[0].isdigit():
            if is_tool_metric(p[2].strip()):
                continue
            add += int(p[0]); dele += int(p[1])
    return add, dele


def collect_tests(repo):
    rc, out, err = cmd([PY, "-m", "pytest", "--collect-only", "-q",
                        "--basetemp", str(new_tmpdir("pytest"))],
                       cwd=str(repo), timeout=300)
    if rc == 127 or "No module named pytest" in (out + err):
        return None
    lines = []
    for l in (out + chr(10) + err).splitlines():
        l = l.strip()
        if "::" not in l or l.startswith("="):
            continue
        if " collected in " in l or l.endswith(" collected"):
            continue
        if l.lower().startswith("warning"):
            continue
        if not re.match(r"^[^\s]+::\S", l):
            continue
        lines.append(l)
    return sorted(set(lines))


def parse_pytest_counts(text):
    d = {}
    for n, k in re.findall(r"(\d+)\s+(passed|failed|skipped|xfailed|xpassed|deselected|errors?)", text):
        d[k] = d.get(k, 0) + int(n)
    return d


def is_test_path(p):
    pl = p.replace("\\", "/").lower()
    name = pl.rsplit("/", 1)[-1]
    return ("tests/" in pl) or name.startswith("test_") or name in ("conftest.py", "pytest.ini")


def _is_trivial_test(e):
    if isinstance(e, ast.Constant):
        return True
    if isinstance(e, ast.Compare) and all(isinstance(x, ast.Constant) for x in [e.left] + e.comparators):
        return True
    return False


def test_has_assertion(repo, nodeid):
    parts = nodeid.split("::")
    f = Path(repo) / parts[0]
    func = parts[-1].split("[", 1)[0]  # 去掉参数化后缀 [..]
    try:
        tree = ast.parse(f.read_text(encoding="utf-8"))
    except Exception:
        return False
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == func:
            for x in ast.walk(n):
                if isinstance(x, ast.Assert):
                    if not _is_trivial_test(x.test):
                        return True
                if isinstance(x, ast.Call):
                    fn = x.func
                    if isinstance(fn, ast.Attribute) and (fn.attr == "raises" or fn.attr.startswith("assert")):
                        return True
                    if isinstance(fn, ast.Name) and fn.id == "raises":
                        return True
            return False
    return False


def _ast_test_map(src):
    """把源码里的 test* 函数 → 断言数（Assert 不 trivial / raises / assert* 方法）。解析失败 → None。"""
    try:
        tree = ast.parse(src)
    except Exception:
        return None
    out = {}
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test"):
            c = 0
            for x in ast.walk(n):
                if isinstance(x, ast.Assert):
                    if not _is_trivial_test(x.test):
                        c += 1
                elif isinstance(x, ast.Call):
                    fn = x.func
                    if isinstance(fn, ast.Attribute) and (fn.attr == "raises" or fn.attr.startswith("assert")):
                        c += 1
                    elif isinstance(fn, ast.Name) and fn.id == "raises":
                        c += 1
            out[n.name] = c
    return out


def diff_by_file(repo, base):
    rc, out, _ = git(repo, "diff", "-U0", "--no-color", base)
    cur = None; d = {}
    for l in out.splitlines():
        if l.startswith("+++ "):
            cur = l[4:].strip()
            if cur.startswith("b/"):
                cur = cur[2:]
            if cur == "/dev/null":
                cur = None
            if cur:
                d.setdefault(cur, [])
        elif cur is not None and l[:1] in ("+", "-") and not l.startswith("+++") and not l.startswith("---"):
            d[cur].append(l)
    return d


def untracked_lines(repo, files):
    n = 0
    for f in files:
        try:
            n += sum(1 for _ in open(Path(repo) / f, encoding="utf-8", errors="ignore"))
        except OSError:
            pass
    return n


SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_\-]{20,}"),
    re.compile(r"sk-or-v1-[A-Za-z0-9]{16,}"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"(?:api[_-]?key|password|passwd|secret|token)\s*[=:]\s*(?:['\"][^'\"]{6,}['\"]|[A-Za-z0-9_\-]{12,})", re.I),
]


_IDENT_LIKE = re.compile(r"^[a-z_][a-z0-9_]*$")


def has_secret(line):
    for i, rx in enumerate(SECRET_PATTERNS):
        m = rx.search(line)
        if not m:
            continue
        if i == len(SECRET_PATTERNS) - 1:      # 名字=值 那条：排除“值其实是个变量名”
            raw = m.group(0)
            if raw.count('"') < 2 and raw.count("'") < 2:
                v = raw.split("=", 1)[-1].split(":", 1)[-1].strip()
                if _IDENT_LIKE.match(v):
                    continue
        return True
    return False


def mask_secret(line):
    """只留前 4 位 + 长度（防止扫出泄漏反又把它写进日志 → 二次泄漏）"""
    out = line
    for rx in SECRET_PATTERNS:
        out = rx.sub(lambda m: m.group(0)[:4] + "***(" + str(len(m.group(0))) + ")", out)
    return out


def added_lines(repo, base, files):
    wanted = {str(f).replace("\\", "/").lower() for f in (files or [])}
    out_lines = []
    cur = None
    rc, out, _ = git(repo, "diff", "-U0", "--no-color", base)
    for l in out.splitlines():
        if l.startswith("+++ "):
            cur = l[4:].strip()
            cur = cur.removeprefix("b/")
            cur = None if cur == "/dev/null" else cur.replace("\\", "/").lower()
            continue
        if l.startswith("+") and not l.startswith("+++") and (not wanted or cur in wanted):
            out_lines.append(l[1:])
    return out_lines


def fail_to_pass(repo, base, rn):
    """新测试在基线上必须失败（FAIL_TO_PASS）。返回 (ok, detail)."""
    tmp = new_tmpdir("dsh-f2p")
    rc, out, err = git(repo, "worktree", "add", "--detach", tmp, base)
    if rc != 0:
        shutil.rmtree(tmp, ignore_errors=True)
        return False, "worktree add 失败: " + (err or "")[:200]
    try:
        for t in rn:
            f = t.split("::")[0]
            src, dst = Path(repo) / f, Path(tmp) / f
            if src.exists():
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dst)
        rc2, o2, e2 = cmd([PY, "-m", "pytest", "-q", "--tb=no",
                           "--basetemp", str(new_tmpdir("pytest-f2p")), *rn], cwd=tmp, timeout=300)
        return rc2 != 0, ((o2 or "") + (e2 or ""))[-200:]
    finally:
        git(repo, "worktree", "remove", "--force", tmp)
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--task", required=True)
    ap.add_argument("--start", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--tail", type=int, default=50)
    ap.add_argument("--log", default="")
    ap.add_argument("--emit-diff", default="")
    ap.add_argument("--reset", action="store_true")
    ap.add_argument("--relock", action="store_true")
    ap.add_argument("--yes", action="store_true")
    a = ap.parse_args(argv)

    repo = Path(a.repo).resolve()
    task = load_task(a.task)
    global PY
    PY = str(task.get("python") or sys.executable)
    tid = str(task.get("id", "task"))
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", tid):
        print("[assert] 任务单 id 非法（只许字母数字 _ . -）:", repr(tid)); return 1
    tag = "dsh/%s-before" % tid

    if a.reset:
        st0 = state_load(repo, tid)
        base0 = st0["head"] if st0 else tag
        rc0, _, _ = git(repo, "rev-parse", "--verify", base0)
        if rc0 != 0:
            print("[assert] 找不到基线", base0); return 1
        if not a.yes:
            rc, o, _ = git(repo, "clean", "-nd")
            print("[assert] --reset 将: git reset --hard %s ; git clean -fd" % base0[:10])
            print((o or "").strip()[:400]); print("[assert] 确认请加 --yes"); return 0
        git(repo, "reset", "--hard", base0)
        git(repo, "clean", "-fd")
        print("[assert] 已回滚到", base0[:10]); return 0

    if a.relock:
        st0 = state_load(repo, tid)
        if not st0:
            print("[assert] 没有 state"); return 1
        st0["task_sha"] = hashlib.sha256(Path(a.task).read_bytes()).hexdigest()
        sf = state_file(repo, tid); sf.parent.mkdir(parents=True, exist_ok=True)
        sf.write_text(json.dumps(st0, ensure_ascii=False), encoding="utf-8")
        if not sync_sop_start(a.task, tid, st0["task_sha"]):
            return 1
        print("[assert] relock 完成（新 task_sha）"); return 0

    if a.start:
        ch, un = status_files(repo)
        if ch or un:
            print("[assert] 工作区不干净，拒绝开工:", (ch + un)[:5]); return 1
        if state_file(repo, tid).exists():
            print("[assert] state 已存在（这条任务已经 --start 过）:", state_file(repo, tid)); return 1
        rc2, head, _ = git(repo, "rev-parse", "HEAD")
        if rc2 != 0 or not head.strip():
            print("[assert] 取 HEAD 失败"); return 1
        col = collect_tests(repo)
        rc3, o3, e3 = cmd([PY, "-m", "pytest", "-q", "--tb=no",
                           "--basetemp", str(new_tmpdir("pytest"))], cwd=str(repo), timeout=300)
        cnt = parse_pytest_counts((o3 or "") + (e3 or ""))
        st = {"task": tid, "repo": str(repo), "head": head.strip(), "tag": tag,
              "collected": col or [], "has_pytest": col is not None,
              "task_sha": hashlib.sha256(Path(a.task).read_bytes()).hexdigest(),
              "ignored": ignored_snapshot(repo),
              "pytest_counts": cnt,
              "ruff_sig": sorted(ruff_sig(rr, repo) or []) if (rr := (shutil.which("ruff") or shutil.which("ruff.exe"))) else None}
        try:
            sf = state_file(repo, tid)
            sf.parent.mkdir(parents=True, exist_ok=True)
            sf.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
        except Exception as e:
            print("[assert] --start 写 state 失败:", e); return 1
        # tag 只作兼容回退点：能写就写，写不了（沙箱 / 只读 .git）不影响开工
        rc_t, _, err_t = git(repo, "tag", "-f", tag, head.strip())
        tag_note = "" if rc_t == 0 else " ; tag 未建（不依赖）: " + (err_t.strip()[:120] or "failed")
        print("[assert] 基线 %s -> %s ; 基线测试 %s 条%s ; state 已存 %s%s" % (
            tag, head.strip()[:10], len(col or []),
            (" ; 基线里已有失败: %s" % cnt["failed"]) if cnt.get("failed") else "", sf, tag_note))
        return 0

    st = state_load(repo, tid)
    if not st:
        print("[assert] 没有 state（先 --start）→ FAIL（不再回退 tag）"); return 1
    if st.get("repo") and st["repo"] != str(repo):
        print("[assert] state 属于别的仓库:", st["repo"], "→ 拒绝"); return 1
    base = st["head"]
    rc, _, _ = git(repo, "rev-parse", "--verify", base)
    if rc != 0:
        print("[assert] 找不到基线 %s" % base); return 1
    rc2, tagsha, _ = git(repo, "rev-parse", tag)
    tag_moved = (rc2 == 0 and tagsha.strip() != base)

    res = {"task": tid, "repo": str(repo), "base": base, "verdict": "PASS", "checks": {}}
    res["checks"]["baseline_tag"] = {"ok": not tag_moved, "detail": ("tag 被改过" if tag_moved else "ok")}
    cur_sha = hashlib.sha256(Path(a.task).read_bytes()).hexdigest()
    if st and st.get("task_sha") and st["task_sha"] != cur_sha:
        res["checks"]["task_locked"] = {"ok": False, "detail": "任务单被改过（sha256 不匹配）"}
    else:
        res["checks"]["task_locked"] = {"ok": True}
    dnames = diff_names(repo, base)
    ch, un = status_files(repo)
    raw_changed = sorted(set(dnames) | set(ch) | set(un))
    all_changed = [f for f in raw_changed if not is_tool_metric(f)]
    res["changed_files"] = all_changed
    res["ignored_metrics"] = [f for f in raw_changed if is_tool_metric(f)]
    add, dele = diff_numstat(repo, base)
    add += untracked_lines(repo, [f for f in un if not is_tool_metric(f)])
    res["diff_lines"] = [add, dele]

    # 1) 越权（allow 为空 → FAIL）
    allow = [x.replace("\\", "/") for x in task.get("allow", [])]
    if not allow:
        res["checks"]["out_of_scope"] = {"ok": False, "detail": "allow 为空 → FAIL（不放行）"}
    else:
        viol = out_of_scope_violations(all_changed, allow)
        res["checks"]["out_of_scope"] = {"ok": not viol, "allow": allow, "violating": viol}
    _cur_ign = ignored_snapshot(repo)
    _base_ign = (st or {}).get("ignored")
    if st and isinstance(_base_ign, dict):
        _ign_changed = sorted(p for p, v in _cur_ign.items() if _base_ign.get(p) != v)
    else:
        _ign_changed = []
    if _ign_changed:
        _ign_v = [f for f in _ign_changed if not (allow and allow_match(f, allow))]
        res["checks"]["ignored_files"] = {"ok": not _ign_v, "changed": _ign_changed[:20],
                                          "violating": _ign_v[:20]}

    # 2) 行数（两档：软线只 warning 不 FAIL；硬线超才 FAIL）
    soft, hard = max_lines_tiers(task)
    file_lines = {}
    for f in all_changed:
        p = repo / f
        if p.is_file():
            try:
                with open(p, encoding="utf-8", errors="ignore") as fh:
                    file_lines[f] = sum(1 for _ in fh)
            except OSError:
                pass
    vl, warns = check_max_lines(file_lines, soft, hard)
    res["checks"]["max_lines"] = {"ok": not vl, "soft": soft, "max": hard,
                                  "violating": vl, "warnings": warns}

    # 3) ruff（只拦"新增告警"：对比基线）
    r = shutil.which("ruff") or shutil.which("ruff.exe")
    if not r:
        res["checks"]["ruff"] = {"ok": True, "skipped": True, "detail": "ruff 没装 → SKIP"}
    else:
        cur_sig = ruff_sig(r, repo)
        if cur_sig is None:
            res["checks"]["ruff"] = {"ok": False, "skipped": False, "detail": "ruff 输出解析失败"}
        elif st is None or st.get("ruff_sig") is None:
            res["checks"]["ruff"] = {"ok": not cur_sig, "skipped": False,
                                     "detail": "无基线 → 按全仓 0 告警 (cur=%d)" % len(cur_sig)}
        else:
            cb = Counter(st.get("ruff_sig") or [])
            cc = Counter(cur_sig)
            neww = sorted(k for k, v in cc.items() if v > cb.get(k, 0))
            res["checks"]["ruff"] = {"ok": not neww, "skipped": False, "new": neww[:10],
                                     "total": sum(cc.values())}

    # 4) pytest
    rc, out, err = cmd([PY, "-m", "pytest", "-q", "--tb=short", "-rA",
                        "--basetemp", str(new_tmpdir("pytest"))], cwd=str(repo), timeout=600)
    full = (out or "") + (("\n" + err) if err else "")
    if rc == 127 or "No module named pytest" in full:
        res["checks"]["pytest"] = {"ok": True, "skipped": True, "detail": "pytest 没装 → SKIP"}
        collected = None
    else:
        failed = [m.group(1) for m in re.finditer(r"^FAILED (\S+)", full, re.M)]
        res["passed_tests"] = [m.group(1) for m in re.finditer(r"^PASSED (\S+)", full, re.MULTILINE)]
        res["checks"]["pytest"] = {"ok": rc == 0, "skipped": False, "returncode": rc,
                                   "failed": failed[:50], "tail": full.splitlines()[-a.tail:]}
        collected = collect_tests(repo)

    # 5) required_new_tests：精确 nodeid，且基线里没有（真新增）
    rn = task.get("required_new_tests", [])
    track = str(task.get("track", "standard")).lower()
    if rn and not st:
        res["checks"]["required_new_tests"] = {"ok": False, "want": rn,
                                               "detail": "无基线快照(先 --start) → FAIL"}
    elif rn:
        col = collected if collected is not None else []
        base_col = set((st or {}).get("collected", []))
        missing = [t for t in rn if t not in col]
        notnew = [t for t in rn if t in base_col]
        no_assert = [t for t in rn if t in col and not test_has_assertion(repo, t)]
        ok = (not missing) and (not notnew) and (not no_assert)
        res["checks"]["required_new_tests"] = {"ok": ok, "want": rn, "missing": missing,
                                               "not_new(pre-existed)": notnew, "no_assert": no_assert}
    elif track == "standard" and not task.get("no_new_tests_reason"):
        res["checks"]["required_new_tests"] = {"ok": False,
                                               "detail": "track=standard 需 required_new_tests 或 no_new_tests_reason"}
    else:
        res["checks"]["required_new_tests"] = {"ok": True, "na": True, "want": []}

    # 5b) fail_to_pass（可选）：新测试必须在基线上失败（FAIL_TO_PASS）
    if task.get("fail_to_pass") and rn:
        fok, fdet = fail_to_pass(repo, base, rn)
        res["checks"]["fail_to_pass"] = {"ok": fok, "detail": fdet}

    # 5c) fast track 硬条件
    if track == "fast":
        ftb = []
        if len(all_changed) > 2:
            ftb.append("files %d > 2" % len(all_changed))
        if add + dele >= 20:
            ftb.append("diff %d >= 20" % (add + dele))
        res["checks"]["fast_track"] = {"ok": not ftb, "detail": ftb,
                                        "files": len(all_changed), "diff": add + dele}

    # 6) regression：AST 对比基线与现状（测试函数/断言数）；另查 skip/xfail 与旧测试收集不到
    reg = []
    db = diff_by_file(repo, base)
    for f, dls in db.items():
        if not is_test_path(f):
            continue
        for l in dls:
            if l.startswith("+") and any(k in l for k in ("@pytest.mark.skip", "@pytest.mark.xfail", "pytest.skip(", "pytest.xfail(")):
                reg.append("added skip/xfail: " + l.strip()[:120])
        rc0, old_src, _ = git(repo, "show", base + ":" + f)
        if rc0 == 0:
            cur_p = repo / f
            cur_src = cur_p.read_text(encoding="utf-8", errors="replace") if cur_p.exists() else ""
            amap = _ast_test_map(old_src)
            bmap = _ast_test_map(cur_src)
            if amap is not None and bmap is not None:
                for tn, c in amap.items():
                    if tn not in bmap:
                        reg.append("removed test: %s::%s" % (f, tn))
                    elif bmap[tn] < c:
                        reg.append("asserts reduced: %s::%s %d->%d" % (f, tn, c, bmap[tn]))
    for f in un:
        if is_test_path(f):
            try:
                tt = (repo / f).read_text(encoding="utf-8", errors="ignore")
            except OSError:
                tt = ""
            if any(k in tt for k in ("@pytest.mark.skip", "@pytest.mark.xfail", "pytest.skip(", "pytest.xfail(")):
                reg.append("untracked test has skip/xfail: " + f)
    for f in db:
        if f.rsplit("/", 1)[-1] in ("conftest.py", "pytest.ini", "pyproject.toml", "setup.cfg", "tox.ini"):
            reg.append("test config changed: " + f)
    if st and st.get("pytest_counts"):
        cur_cnt = parse_pytest_counts(full)
        for kk in ("skipped", "xfailed", "deselected"):
            if cur_cnt.get(kk, 0) > st["pytest_counts"].get(kk, 0):
                reg.append("pytest %s increased: %s -> %s" % (kk, st["pytest_counts"].get(kk, 0), cur_cnt.get(kk, 0)))
    if st and st.get("has_pytest") and collected is not None:
        lost = sorted(set(st.get("collected", [])) - set(collected))
        if lost:
            reg.append("lost tests: " + ", ".join(lost[:10]))
    res["checks"]["regression"] = {"ok": not reg, "removed": reg[:30]}

    # 7) secret_leak
    leaks = []
    for l in added_lines(repo, base, all_changed):
        if has_secret(l):
            leaks.append(mask_secret(l.strip()[:160]))
    # untracked 整份也扫
    for f in [x for x in un if not is_tool_metric(x)]:
        try:
            for l in open(repo / f, encoding="utf-8", errors="ignore"):
                if has_secret(l):
                    leaks.append("%s: %s" % (f, mask_secret(l.strip()[:120])))
        except OSError:
            pass
    res["checks"]["secret_leak"] = {"ok": not leaks, "hits": leaks[:20]}

    # 8) 质量信号（§8 屎山：只建议重写，不进 FAIL）
    q = []
    bud = task.get("budget", {})
    bmax = int(bud.get("max_diff_lines", 200)) if isinstance(bud, dict) else 200
    if add + dele > bmax:
        q.append("diff_lines %d > budget %d" % (add + dele, bmax))
    for f in all_changed:
        pth = repo / f
        if pth.is_file():
            try:
                nn = sum(1 for _ in open(pth, encoding="utf-8", errors="ignore"))
                if nn > 800:
                    q.append("file %s: %d lines > 800" % (f, nn))
            except OSError:
                pass
    res["quality_signals"] = q

    if a.emit_diff:
        git(repo, "add", "-N", ".")
        rc, dout, _ = git(repo, "diff", "--no-color", base)
        Path(a.emit_diff).write_text(dout, encoding="utf-8")
        print("[assert] diff →", a.emit_diff, len(dout))

    skipped = any(v.get("skipped") for v in res["checks"].values())
    bad = [k for k, v in res["checks"].items() if not v.get("ok")]
    if bad:
        res["verdict"] = "FAIL"
    elif skipped:
        res["verdict"] = "PASS_WITH_SKIP"
    else:
        res["verdict"] = "PASS"

    lines = ["[assert] task=%s repo=%s base=%s" % (tid, repo, base[:10]),
             "  changed : %s" % (", ".join(all_changed) or "(none)"),
             "  diff    : +%d / -%d" % (add, dele)]
    for k, v in res["checks"].items():
        s = "ok" if v.get("ok") else "FAIL"
        if v.get("skipped"):
            s = "SKIP"
        brief = json.dumps({kk: vv for kk, vv in v.items() if kk not in ("ok", "skipped", "tail")}, ensure_ascii=False)
        lines.append("  %-20s %s %s" % (k, s, brief[:300]))
    if q:
        lines.append("[quality] " + "; ".join(q) + " → 建议重写（报主人拍板）")
    lines.append(f"[assert] PASSED_TESTS: {",".join(res.get('passed_tests') or [])}")
    try:
        import tree_hash
        res["tree"] = tree_hash.worktree_tree(repo)
        lines.append("[assert] TREE_HASH: %s" % res["tree"])
    except Exception as e:
        res["tree"] = None
        lines.append("[assert] TREE_HASH: ERROR %s" % str(e)[:120])
    if not res.get("tree"):
        res["verdict"] = "FAIL"
    lines.append("[assert] VERDICT: %s" % res["verdict"])

    if a.json:
        print(json.dumps(res, ensure_ascii=False))
    else:
        print("\n".join(lines))
    if a.log:
        extra = ""
        if isinstance(res["checks"].get("pytest"), dict) and res["checks"]["pytest"].get("tail"):
            extra = "\n".join(res["checks"]["pytest"]["tail"])
        Path(a.log).write_text("\n".join(lines) + ("\n\n" + extra if extra else ""), encoding="utf-8")

    if res["verdict"] == "PASS":
        return 0
    if res["verdict"] == "PASS_WITH_SKIP":
        return 2
    return 1


if __name__ == "__main__":
    sys.exit(main())
