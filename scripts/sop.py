# -*- coding: utf-8 -*-
"""sop.py — 调度官 SOP 的「固定流程」写成代码。

用法（在 dsh-review-pipeline 仓库里跑）：
  python scripts/sop.py preflight --repo R --workdir W
  python scripts/sop.py orig       --workdir W [--out PATH] [--session-file F]
  python scripts/sop.py plan       --workdir W
  python scripts/sop.py child-draft --workdir W --child T-xxxx-01
  python scripts/sop.py start      --repo R --child-dir D
  python scripts/sop.py gate       --repo R --child-dir D
  python scripts/sop.py commit     --repo R --child-dir D [--message M]
  python scripts/sop.py commit --prepare --repo R --child-dir D [--message M]
  python scripts/sop.py commit --apply   --repo R --child-dir D
  python scripts/sop.py integrate  --repo R --workdir W
  python scripts/sop.py status     --workdir W
  python scripts/sop.py paper-lint --workdir W [--out PATH]
  python scripts/sop.py new        --workdir W --child C [--id ID --parent P ...]
  python scripts/sop.py new        --out PATH --id ID [--parent P ...]

W = 工件目录（repo 外），结构：
  W/00_orig.txt  W/01_parent.md  W/03_split.json ...
  W/subtasks/<child>/01_orig.txt 02_task.md 03_draft.json 04_assert.log 04_diff.txt 05_context.md 05_review.json
  W/integration/04_assert.log 04_diff.txt 05_coverage.md 05_review.json
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
PY = sys.executable


def sh(args, cwd=None):
    r = subprocess.run(args, cwd=cwd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return r.returncode, (r.stdout or ""), (r.stderr or "")


def tmp_root():
    """临时目录根：运行目录（DSH_LEDGER 同目录）> state 目录（DSH_STATE_DIR）> 仓库 _probe/tmp。

    系统 temp 不在沙箱授权里；运行目录 / state 目录是继承授权的普通目录。
    """
    led = (os.environ.get("DSH_LEDGER") or "").strip()
    if led:
        return Path(led).parent
    state = (os.environ.get("DSH_STATE_DIR") or "").strip()
    if state:
        return Path(state)
    return ROOT / "_probe" / "tmp"


def env_prefix():
    """当前进程 env 的 DSH_STATE_DIR / DSH_LEDGER → PowerShell 前缀（没设就不带）。"""
    parts = []
    for name in ("DSH_STATE_DIR", "DSH_LEDGER"):
        val = (os.environ.get(name) or "").strip()
        if val:
            esc = val.replace("'", "''")
            parts.append(f"$env:{name}='{esc}';")
    return (" ".join(parts) + " ") if parts else ""


def with_env_prefix(command):
    """给 python 命令加当前 env 前缀；「写 …」这类非命令说明原样返回。"""
    c = str(command).strip()
    if not c.startswith("python "):
        return command
    return env_prefix() + c


def new_tmpdir(prefix="dsh"):
    """在 tmp_root() 下用 os.makedirs 建普通临时目录（不用系统临时目录），进程结束时清理。"""
    import atexit
    import shutil
    import uuid
    d = tmp_root() / "tmp" / f"{prefix}-{uuid.uuid4().hex[:12]}"
    os.makedirs(d, exist_ok=True)
    atexit.register(shutil.rmtree, d, ignore_errors=True)
    return d


def load_toml(path):
    txt = Path(path).read_text(encoding="utf-8", errors="replace")
    m = re.search(r"```toml\s*\n(.*?)```", txt, re.S)
    return tomllib.loads(m.group(1)) if m else {}


def extract_json(text):
    dec = json.JSONDecoder()
    for i, ch in enumerate(text):
        if ch == "{":
            try:
                obj, _ = dec.raw_decode(text[i:])
                return obj
            except Exception:
                continue
    return None


def file_sha(p):
    import hashlib
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def task_sha(p):
    """任务单 sha，与 judge.inputs_of / flow_check._task_sha 同口径（文本读入、统一换行后的 utf-8）。"""
    import hashlib
    try:
        return hashlib.sha256(Path(p).read_text(encoding="utf-8", errors="replace").encode("utf-8")).hexdigest()
    except OSError:
        return ""


def _inputs_task_sha(p):
    try:
        obj = json.loads(Path(p).read_text(encoding="utf-8"))
        return str(((obj.get("_inputs") or {}).get("task_sha")) or "")
    except (OSError, ValueError, AttributeError):
        return ""


def require_fresh_draft(D):
    """03_draft.json._inputs.task_sha 必须等于当前 02_task.md 的 sha；relock 后旧 draft 作废。"""
    D = Path(D)
    want = task_sha(D / "02_task.md")
    got = _inputs_task_sha(D / "03_draft.json")
    if want and got == want:
        return True
    print(f"[sop] 03_draft.json._inputs.task_sha={got or '(缺失)'} 与当前 02_task.md sha={want or '(缺失)'} 不符（任务单已改/relock，旧审单作废）"
          f" → 请重跑 child-draft：python scripts/sop.py child-draft --workdir {D.parent.parent} --child {D.name}")
    return False


def require_fresh_plan(W):
    """03_plan_review.json._inputs.task_sha 必须等于当前 01_parent.md 的 sha；relock 后旧拆单审查作废。"""
    W = Path(W)
    want = task_sha(W / "01_parent.md")
    got = _inputs_task_sha(W / "03_plan_review.json")
    if want and got == want:
        return True
    print(f"[sop] 03_plan_review.json._inputs.task_sha={got or '(缺失)'} 与当前 01_parent.md sha={want or '(缺失)'} 不符（任务单已改/relock，旧拆单审查作废）"
          f" → 请重跑 sop plan：python scripts/sop.py plan --workdir {W}")
    return False


def require_fresh_child_drafts(W):
    """集成前：subtasks 下每个带 02_task.md 的子单，其 03_draft.json 必须绑定当前子单 sha。"""
    sub = Path(W) / "subtasks"
    if not sub.is_dir():
        return True
    for d in sorted(x for x in sub.iterdir() if x.is_dir()):
        if (d / "02_task.md").exists() and not require_fresh_draft(d):
            return False
    return True


def draft_fresh(D):
    """子单 03_draft.json 的 _inputs.task_sha 是否等于当前 02_task.md 的 sha。"""
    D = Path(D)
    want = task_sha(D / "02_task.md")
    return bool(want) and _inputs_task_sha(D / "03_draft.json") == want


def plan_fresh(W):
    """父单 03_plan_review.json 的 _inputs.task_sha 是否等于当前 01_parent.md 的 sha。"""
    W = Path(W)
    want = task_sha(W / "01_parent.md")
    return bool(want) and _inputs_task_sha(W / "03_plan_review.json") == want


def state_add(W, cmd, tid, task_sha, extra=None):
    import datetime as _dt
    p = Path(W) / ".sop" / "state.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    rec = {"ts": _dt.datetime.now().isoformat(timespec="seconds"), "cmd": cmd,
           "tid": tid, "task_sha": task_sha, "ok": True}
    if extra:
        rec.update(extra)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def state_has(W, cmd, tid, task_sha):
    p = Path(W) / ".sop" / "state.jsonl"
    if not p.exists():
        return False
    for line in p.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get("cmd") == cmd and r.get("tid") == tid and r.get("task_sha") == task_sha and r.get("ok"):
            return True
    return False


def bump_round(tid):
    """round_guard --bump：轮数 +1；返回 (rc, rounds)。rounds 从输出里解析，解析不到为 None。"""
    rc, out, err = sh([PY, "-X", "utf8", str(SCRIPTS / "round_guard.py"), "--task", tid, "--bump"])
    text = (out or err or "").strip()
    if text:
        print(text)
    m = re.search(r"rounds=(\d+)", text)
    return rc, (int(m.group(1)) if m else None)


def bump_on_flag(tid):
    rc, _round = bump_round(tid)
    return rc


EXECUTOR_MODEL_DEFAULT = "deepseek/deepseek-v4.1-flash-1214"


def executor_model():
    return (os.environ.get("DSH_EXECUTOR_MODEL") or "").strip() or EXECUTOR_MODEL_DEFAULT


def _ledger_log(**kw):
    try:
        import ledger
        ledger.log(**kw)
    except (ImportError, OSError) as e:
        print("[ledger] warn:", e)


def begin_round(tid):
    """start 成功后：round_guard --begin + ledger 记执行器模型（kind=executor, stage=start）"""
    rc, out, err = sh([PY, "-X", "utf8", str(SCRIPTS / "round_guard.py"),
                       "--task", tid, "--begin"])
    print((out or err or "").strip())
    if rc != 0:
        print(f"[sop] round_guard --begin 失败 rc={rc}（不拦 start）")
    _ledger_log(kind="executor", model=executor_model(), task=tid, stage="start")
    return rc


def tree_hash_matches(repo, expect):
    if not expect:
        return False
    rc, _, _ = sh([PY, "-X", "utf8", str(SCRIPTS / "tree_hash.py"), "--repo", str(repo), "--expect", expect])
    return rc == 0


def tree_matches(repo, log_text):
    m = re.search(r"\[assert\] TREE_HASH:\s*([0-9a-f]{40})", log_text)
    if not m:
        return False
    return tree_hash_matches(repo, m.group(1))


def is_pass_json(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8")).get("verdict") == "PASS"
    except (OSError, ValueError):
        return False


def kb_ok(W):
    p = Path(W) / "00_kb.md"
    try:
        return p.exists() and bool(p.read_text(encoding="utf-8").strip())
    except OSError:
        return False


def judge_rc_ok(rc):
    return rc in (0, 3)


def judge_json(args, out_path):
    rc, out, err = sh([PY, "-X", "utf8", str(SCRIPTS / "judge.py")] + args + ["--out", str(out_path)])
    if err and "⚠" in err:
        print(err.strip())
    if not judge_rc_ok(rc):
        print(f"[sop] judge rc={rc}（JUDGE_ERROR/异常）→ 不解析输出")
        return rc, None
    try:
        obj = json.loads(Path(out_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        obj = extract_json(out)
        if obj is None:
            print("[sop] judge 无可解析 JSON: rc=%s %s" % (rc, (err or out)[:300]))
            return rc or 4, None
        Path(out_path).write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    return rc, obj


def is_pass(out):
    """精确匹配一行 [assert] VERDICT: PASS（PASS_WITH_SKIP 不算）。"""
    return any(ln.strip() == "[assert] VERDICT: PASS" for ln in out.splitlines())


METRIC_FILES = ("docs/metrics/ledger.jsonl", "docs/metrics/rounds.json", "docs/metrics/kb_log.jsonl")


def clean_metrics(repo):
    """assert 跑前：把工作树有改动的 metrics 还原（避免脏 metrics 污染 TREE_HASH）。

    只处理 tracked 且工作树有改动的三张 metrics；不碰别的文件。
    返回被还原的相对路径列表。
    """
    if not repo:
        return []
    cleaned = []
    for rel in METRIC_FILES:
        _rc, out, _ = sh(["git", "-C", repo, "status", "--porcelain",
                          "--untracked-files=no", "--", rel])
        if out.strip():
            sh(["git", "-C", repo, "checkout", "--", rel])
            cleaned.append(rel)
    if cleaned:
        print("[sop] 还原脏 metrics:", ", ".join(cleaned))
    return cleaned


def frozen_gate_scripts(repo, tid):
    """从基线（state 里的 head，退回 tag dsh/<tid>-before）取 scripts/*.py 冻结副本到临时目录，返回该 scripts 目录。

    返回 None 表示取不到（gate 必须失败关闭，不能退回去跑工作树里的门禁脚本）。
    临时目录在进程结束时清理。
    """
    import tarfile
    tmp = new_tmpdir("dsh-gate")
    tar_path = tmp / "scripts.tar"
    ref = baseline_ref(repo, tid)
    rc, out, err = sh(["git", "-C", str(repo), "archive", "--format=tar",
                       "--output", str(tar_path), ref, "scripts"])
    if rc != 0 or not tar_path.exists():
        print(f"[sop] 取基线门禁脚本失败 rc={rc} ref={ref}: {(err or out).strip()[:200]}")
        return None
    dest = tmp / "scripts"
    dest.mkdir(parents=True)
    try:
        with tarfile.open(tar_path) as tf:
            for m in tf.getmembers():
                parts = m.name.replace("\\", "/").split("/")
                if not m.isfile() or len(parts) != 2 or parts[0] != "scripts" or not parts[1].endswith(".py"):
                    continue
                src = tf.extractfile(m)
                if src is not None:
                    (dest / parts[1]).write_bytes(src.read())
    except (OSError, tarfile.TarError) as e:
        print("[sop] 解冻结门禁脚本失败:", e)
        return None
    for need in ("assert.py", "run_with_guard.py"):
        if not (dest / need).exists():
            print(f"[sop] 基线 {ref} 里缺 scripts/{need} —— 拒绝用工作树门禁脚本")
            return None
    return dest


def commit_ledger(repo, label):
    """判官/round_guard/kb_lookup 会写脏 metrics（tracked）→ 一起单独提交（有脏就加）。"""
    if not repo:
        return 0
    dirty = []
    for rel in METRIC_FILES:
        _rc, out, _ = sh(["git", "-C", repo, "status", "--porcelain", "--", rel])
        if out.strip():
            dirty.append(rel)
    if not dirty:
        return 0
    sh(["git", "-C", repo, "add", "--"] + dirty)
    sh(["git", "-C", repo, "-c", "user.name=kit", "-c", "user.email=kit@local",
        "commit", "-q", "-m", "ledger: %s" % label])
    return 0


def child_glob(W):
    return str(Path(W) / "subtasks" / "*" / "02_task.md")


def confirm_ok(W):
    import hashlib
    p = Path(W) / "01_confirm.txt"
    try:
        rec = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(rec, dict) or not str(rec.get("text", "")).strip():
            return False
        sha = hashlib.sha256((Path(W) / "01_parent.md").read_bytes()).hexdigest()
        return rec.get("parent_sha") == sha
    except (OSError, ValueError):
        return False


def require_confirm(W):
    if not confirm_ok(W):
        print("[sop] 缺 01_confirm.txt（或为空）—— 先让主人确认：sop.py confirm --workdir W --text \"主人确认的原话\"")
        return False
    return True


def parent_started(repo, task_path):
    d = load_toml(task_path)
    parent = str(d.get("parent") or "").strip()
    if not parent:
        return True, ""
    if tag_exists(repo, parent):
        return True, ""
    return False, f"父单还没 assert --start（缺 state 基线 / tag dsh/{parent}-before）"


def tag_exists(repo, tid):
    """该任务是否已经 --start：优先看 repo 外的 state 基线，兼容旧 tag。"""
    if state_baseline(repo, tid):
        return True
    rc, _, _ = sh(["git", "-C", str(repo), "rev-parse", "--verify", "--quiet",
                   "refs/tags/dsh/%s-before" % tid])
    return rc == 0


_ASSERT_MOD = None


def _assert_mod():
    """加载 assert.py 读 state（assert 是关键字，不能直接 import）。"""
    global _ASSERT_MOD
    if _ASSERT_MOD is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location("dsh_assert_state", SCRIPTS / "assert.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _ASSERT_MOD = mod
    return _ASSERT_MOD


def state_baseline(repo, tid):
    """assert --start 存在 repo 外 state 的基线 head；没有/无效返回 None。"""
    try:
        st = _assert_mod().state_load(Path(repo).resolve(), tid)
    except (OSError, ImportError, AttributeError, ValueError):
        return None
    if not isinstance(st, dict):
        return None
    head = str(st.get("head") or "").strip()
    if not head:
        return None
    rc, out, _ = sh(["git", "-C", str(repo), "rev-parse", "--verify", "--quiet", head + "^{commit}"])
    return out.strip() if rc == 0 and out.strip() else None


def baseline_ref(repo, tid):
    """基线 ref：state 基线 head 优先，退回兼容 tag dsh/<tid>-before。"""
    return state_baseline(repo, tid) or ("dsh/%s-before" % tid)


def _isatty():
    try:
        return bool(sys.stdin.isatty())
    except OSError:
        return False


def cmd_confirm(a):
    import hashlib
    W = Path(a.workdir).resolve()
    if not _isatty():
        print("[sop] confirm 必须在真终端里跑（stdin 不是 tty）")
        return 1
    pp = W / "01_parent.md"
    sha = hashlib.sha256(pp.read_bytes()).hexdigest() if pp.exists() else ""
    if getattr(a, "challenge", "") != sha[:6]:
        print(f"[sop] challenge 不符：请手敲父单 sha 前 6 位（{sha[:6]}）→ 加 --challenge 再跑")
        return 1
    rec = {"text": a.text.strip(), "parent_sha": sha}
    (W / "01_confirm.txt").write_text(json.dumps(rec, ensure_ascii=False) + "\n", encoding="utf-8")
    print("[sop] 已记录确认 ->", W / "01_confirm.txt")
    return 0


def cmd_preflight(a):
    repo, W = Path(a.repo).resolve(), Path(a.workdir).resolve()
    rc, out, _ = sh(["git", "-C", str(repo), "status", "--porcelain"])
    if out.strip():
        print("[sop] 工作区不干净：\n" + out.strip()[:600]); return 1
    for f in ("00_orig.txt", "01_parent.md"):
        if not (W / f).exists():
            print("[sop] 缺", W / f); return 1
    if not kb_ok(W):
        print("[sop] 缺 00_kb.md（或为空）—— 先 kb_lookup --out 00_kb.md"); return 1
    rc, out, err = sh([PY, "-X", "utf8", str(SCRIPTS / "plan_check.py"),
                       "--parent", str(W / "01_parent.md"),
                       "--children", child_glob(W),
                       "--out", str(W / "03_split.json")])
    print((out or "").strip() or (err or "").strip())
    return rc


def cmd_orig(a):
    """写单前自动生成原话文件：调 orig_from_session.py，默认写 W/00_orig.txt。"""
    W = Path(a.workdir).resolve()
    out = Path(a.out).resolve() if getattr(a, "out", "") else W / "00_orig.txt"
    args = [PY, "-X", "utf8", str(SCRIPTS / "orig_from_session.py"), "--out", str(out)]
    sf = getattr(a, "session_file", "") or ""
    if sf:
        args += ["--session-file", sf]
    rc, o, e = sh(args)
    text = (o or e or "").strip()
    if text:
        print(text)
    return rc


def cmd_plan(a):
    W = Path(a.workdir).resolve()
    rules = ROOT / "docs" / "judge-rules.md"
    rc1, o1 = judge_json(["--stage", "draft", "--task", str(W / "01_parent.md"),
                          "--orig", str(W / "00_orig.txt"), "--rules", str(rules)],
                         W / "03_parent_draft.json")
    rc2, o2 = judge_json(["--stage", "plan", "--task", str(W / "01_parent.md"),
                          "--orig", str(W / "00_orig.txt"),
                          "--children", child_glob(W)], W / "03_plan_review.json")
    print("[sop] parent draft:", (o1 or {}).get("verdict"), " plan:", (o2 or {}).get("verdict"))
    commit_ledger(getattr(a, "repo", ""), "plan")
    return 0 if (o1 or {}).get("verdict") == "PASS" and (o2 or {}).get("verdict") == "PASS" else 1


def cmd_child_draft(a):
    W = Path(a.workdir).resolve(); D = W / "subtasks" / a.child
    if not (D / "01_orig.txt").exists():
        print("[sop] 缺", D / "01_orig.txt"); return 1
    args = ["--stage", "draft", "--task", str(D / "02_task.md"),
            "--orig", str(D / "01_orig.txt")]
    parent = W / "01_parent.md"
    if parent.exists():
        args += ["--parent", str(parent)]
    rules = ROOT / "docs" / "judge-rules.md"
    if rules.exists():
        args += ["--rules", str(rules)]
    rc, obj = judge_json(args, D / "03_draft.json")
    print("[sop] child draft:", a.child, (obj or {}).get("verdict"))
    commit_ledger(getattr(a, "repo", ""), a.child)
    return 0 if (obj or {}).get("verdict") == "PASS" else 1


def cmd_start(a):
    if not require_confirm(Path(a.child_dir).resolve().parent.parent):
        return 1
    if not require_fresh_draft(Path(a.child_dir).resolve()):
        return 1
    if not require_fresh_plan(Path(a.child_dir).resolve().parent.parent):
        return 1
    if not is_pass_json(Path(a.child_dir) / "03_draft.json"):
        print("[sop] 03_draft.json 不是 PASS —— 审单通过才能 start"); return 1
    _ok, _msg = parent_started(a.repo, Path(a.child_dir) / "02_task.md")
    if not _ok:
        print("[sop]", _msg)
        return 1
    rc, out, err = sh([PY, "-X", "utf8", str(SCRIPTS / "assert.py"), "--repo", a.repo,
                       "--task", str(Path(a.child_dir) / "02_task.md"), "--start"])
    print((out or err or "").strip()[-400:])
    if rc == 0:
        _d = Path(a.child_dir).resolve()
        _tid = load_toml(_d / "02_task.md").get("id", _d.name)
        state_add(_d.parent.parent, "start", _tid, file_sha(_d / "02_task.md"))
        begin_round(_tid)
    return rc


def cmd_gate(a):
    D = Path(a.child_dir).resolve(); repo = a.repo
    if not require_confirm(D.parent.parent):
        return 1
    if not require_fresh_draft(D):
        return 1
    if not require_fresh_plan(D.parent.parent):
        return 1
    if not is_pass_json(D / "03_draft.json"):
        print("[sop] 03_draft.json 不是 PASS —— 审单通过才能 gate"); return 1
    tid = load_toml(D / "02_task.md").get("id", D.name)
    if not state_has(D.parent.parent, "start", tid, file_sha(D / "02_task.md")):
        print("[sop] 状态机：没有 start 成功记录（或 task_sha 不符）→ 拒绝 gate"); return 1
    if not tag_exists(repo, tid):
        print("[sop] 还没 assert --start（缺 state 基线 / tag dsh/%s-before）—— 先 start 再改代码" % tid); return 1
    clean_metrics(repo)
    log = D / "04_assert.log"; diff = D / "04_diff.txt"; ctx = D / "05_context.md"
    frozen = frozen_gate_scripts(repo, tid)
    if not frozen:
        return 1
    rc, g_out, g_err = sh([PY, "-X", "utf8", str(frozen / "run_with_guard.py"),
                           "--log", str(log), "--no-progress", "180", "--hard", "1800",
                           "--", PY, "-X", "utf8", str(frozen / "assert.py"), "--repo", repo,
                           "--task", str(D / "02_task.md"), "--log", str(log),
                           "--emit-diff", str(diff)])
    try:
        out = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
    except OSError:
        out = ""
    if not out.strip():
        out = g_out or ""
    err = g_err or ""
    if not is_pass(out) or rc != 0:
        print("[sop] assert 没过:\n", (out or err)[-800:])
        _rc_b, _round = bump_round(tid)
        state_add(D.parent.parent, "round", tid, file_sha(D / "02_task.md"),
                  {"reason": "assert_fail", "round": _round, "round_guard_rc": _rc_b})
        print("进入 Round2：换模型 + 失败日志 + 回滚基线")
        return 1
    sh([PY, "-X", "utf8", str(SCRIPTS / "review_pack.py"), "--repo", repo,
        "--task", str(D / "02_task.md"), "--base", baseline_ref(repo, tid),
        "--assert-log", str(log), "--out", str(ctx), "--orig-dir", str(D.parent.parent)])
    rc, obj = judge_json(["--stage", "review", "--task", str(D / "02_task.md"),
                          "--diff", str(diff), "--assert-log", str(log),
                          "--context", str(ctx)], D / "05_review.json")
    _v = (obj or {}).get("verdict")
    print("[sop] review:", _v)
    if _v == "PASS":
        state_add(D.parent.parent, "gate", tid, file_sha(D / "02_task.md"))
    elif _v == "FLAG":
        bump_on_flag(tid)
    return 0 if _v == "PASS" else 3


COMMIT_MANIFEST = "06_commit.json"


def _commit_tid(D):
    D = Path(D)
    return load_toml(D / "02_task.md").get("id", D.name)


def commit_prepare(a):
    """commit --prepare：校验 + 把提交清单（files / TREE_HASH / message）写进运行目录，不写仓库。"""
    import datetime as _dt
    D = Path(a.child_dir).resolve(); repo = a.repo
    if not require_confirm(D.parent.parent):
        return 1
    if not require_fresh_draft(D):
        return 1
    if not require_fresh_plan(D.parent.parent):
        return 1
    if not is_pass_json(D / "05_review.json"):
        print("[sop] 05_review.json 不是 PASS —— 复核通过才能提交"); return 1
    tid = _commit_tid(D)
    if not tag_exists(repo, tid):
        print("[sop] 还没 assert --start —— 先 start 再改代码"); return 1
    try:
        log = (D / "04_assert.log").read_text(encoding="utf-8", errors="replace")
    except OSError:
        print("[sop] 缺 assert 日志:", D / "04_assert.log"); return 1
    m = re.search(r"^\s*changed\s*:\s*(.+)$", log, re.M)
    files = [x.strip() for x in m.group(1).split(",")] if m else []
    files = [f for f in files if f and f != "(none)"]
    if not files:
        print("[sop] assert 日志里没有 changed 列表"); return 1
    if not state_has(D.parent.parent, "gate", tid, file_sha(D / "02_task.md")):
        print("[sop] 状态机：没有 gate PASS 记录 → 拒绝提交"); return 1
    h = re.search(r"\[assert\] TREE_HASH:\s*([0-9a-f]{40})", log)
    if not h:
        print("[sop] assert 日志里没有 TREE_HASH"); return 1
    msg = getattr(a, "message", "") or str(tid)
    man = {"tid": str(tid), "task_sha": file_sha(D / "02_task.md"), "files": files,
           "tree_hash": h.group(1), "message": msg,
           "repo": str(Path(repo).resolve()) if repo else "",
           "prepared_at": _dt.datetime.now().isoformat(timespec="seconds")}
    mp = D / COMMIT_MANIFEST
    mp.write_text(json.dumps(man, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("[sop] commit prepared:", tid, "->", mp)
    return 0


def commit_apply(a):
    """commit --apply：只读 06_commit.json + git add/commit（含 ledger），不写运行目录。"""
    D = Path(a.child_dir).resolve(); repo = a.repo
    mp = D / COMMIT_MANIFEST
    try:
        man = json.loads(mp.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        print(f"[sop] 缺提交清单 {mp.name}（或不是合法 JSON）→ 先跑 commit --prepare"); return 1
    if not isinstance(man, dict):
        print(f"[sop] {mp.name} 格式不对 → 先跑 commit --prepare"); return 1
    tid = str(man.get("tid") or "").strip()
    msg = str(man.get("message") or "").strip()
    expect = str(man.get("tree_hash") or "").strip()
    files = [str(x).strip() for x in (man.get("files") or []) if str(x).strip()]
    if not (tid and msg and expect and files):
        print(f"[sop] {mp.name} 缺 tid/message/tree_hash/files → 先重跑 commit --prepare"); return 1
    want_sha = str(man.get("task_sha") or "").strip()
    if want_sha and want_sha != file_sha(D / "02_task.md"):
        print(f"[sop] {mp.name} 与当前 02_task.md 不符（任务单已改/relock）→ 先重跑 commit --prepare"); return 1
    _lp = Path(repo) / "docs" / "metrics" / "ledger.jsonl"
    _saved = _lp.read_bytes() if _lp.exists() else None
    _dirty = sh(["git", "-C", repo, "status", "--porcelain", "--", "docs/metrics/ledger.jsonl"])[1].strip()
    if _dirty:
        sh(["git", "-C", repo, "checkout", "--", "docs/metrics/ledger.jsonl"])
    _ok = tree_hash_matches(repo, expect)
    if _dirty and _saved is not None:
        _lp.write_bytes(_saved)
    if not _ok:
        print("[sop] worktree tree != assert 日志 TREE_HASH —— 拒绝提交"); return 1
    rc, out, err = sh(["git", "-C", repo, "add", "--"] + files)
    if rc != 0:
        print("[sop] git add 失败:", (err or out)[:300]); return 1
    rc, out, err = sh(["git", "-C", repo, "-c", "user.name=kit", "-c", "user.email=kit@local",
                       "commit", "-q", "-m", msg])
    if rc != 0:
        print("[sop] commit 失败:", (err or out)[:300]); return 1
    rc, out, err = sh([PY, "-X", "utf8", str(SCRIPTS / "tree_hash.py"), "--repo", repo,
                       "--expect", expect, "--head"])
    if rc != 0:
        print("[sop] tree_hash 不一致:", (out or err)[:200]); return 1
    commit_ledger(repo, tid)
    print("[sop] committed:", tid, "| tree OK")
    return 0


def cmd_commit(a):
    """默认 = prepare + apply（兼容旧 commit）；--prepare / --apply 各自只做一半。"""
    mode = getattr(a, "mode", "")
    if mode == "prepare":
        return commit_prepare(a)
    if mode == "apply":
        rc = commit_apply(a)
        if rc == 0:
            D = Path(a.child_dir).resolve()
            state_add(D.parent.parent, "commit", _commit_tid(D), file_sha(D / "02_task.md"))
        return rc
    rc = commit_prepare(a)
    if rc != 0:
        return rc
    rc = commit_apply(a)
    if rc != 0:
        return rc
    D = Path(a.child_dir).resolve()
    state_add(D.parent.parent, "commit", _commit_tid(D), file_sha(D / "02_task.md"))
    return 0


def build_coverage(W):
    W = Path(W)
    lines = ["# 覆盖表（父验收 → 子单 → 复核 → 测试）", "",
             "| 子单 | covers | 复核 | 新测试 |", "|---|---|---|---|"]
    for d in sorted((W / "subtasks").iterdir()):
        if not d.is_dir() or not (d / "02_task.md").exists():
            continue
        td = load_toml(d / "02_task.md")
        v = "?"
        if (d / "05_review.json").exists():
            try:
                v = json.loads((d / "05_review.json").read_text(encoding="utf-8")).get("verdict", "?")
            except Exception:
                v = "?"
        lines.append("| %s | %s | %s | %s |" % (
            td.get("id", d.name), ", ".join(td.get("covers") or []), v,
            ", ".join(td.get("required_new_tests") or [])))
    return "\n".join(lines) + "\n"


def deliverable_mds(W):
    """W 下的交付物 md（*.md，排除 01_parent.md）→ [(name, text)]"""
    out = []
    for p in sorted(Path(W).glob("*.md")):
        if p.name == "01_parent.md":
            continue
        try:
            txt = p.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue
        if txt:
            out.append((p.name, txt))
    return out


def build_integration_context(W):
    """集成判官的 context：覆盖表 + 00_orig.txt（如有） + W 下的交付物 md 内容"""
    W = Path(W)
    ctx = build_coverage(W)
    orig = W / "00_orig.txt"
    if orig.is_file():
        try:
            otxt = orig.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            otxt = ""
        if otxt:
            ctx = "## 主人原话（00_orig.txt）\n\n" + otxt + "\n\n" + ctx
    for name, txt in deliverable_mds(W):
        ctx += f"\n## 交付物: {name}\n\n{txt}\n"
    return ctx


def cmd_integrate(a):
    W = Path(a.workdir).resolve(); repo = a.repo
    if not require_confirm(W):
        return 1
    if not require_fresh_plan(W):
        return 1
    if not require_fresh_child_drafts(W):
        return 1
    parent = load_toml(W / "01_parent.md").get("id", "parent")
    inter = W / "integration"; inter.mkdir(exist_ok=True)
    clean_metrics(repo)
    rc, out, err = sh([PY, "-X", "utf8", str(SCRIPTS / "assert.py"), "--repo", repo,
                       "--task", str(W / "01_parent.md"), "--log", str(inter / "04_assert.log"),
                       "--emit-diff", str(inter / "04_diff.txt")])
    if not is_pass(out) or rc != 0:
        print("[sop] 集成 assert 没过:\n", (out or err)[-800:]); return 1
    cov = inter / "05_coverage.md"
    cov.write_text(build_integration_context(W), encoding="utf-8")
    rc, obj = judge_json(["--stage", "integration", "--task", str(W / "01_parent.md"),
                          "--diff", str(inter / "04_diff.txt"),
                          "--assert-log", str(inter / "04_assert.log"),
                          "--context", str(cov)], inter / "05_review.json")
    print("[sop] integration:", (obj or {}).get("verdict"))
    if (obj or {}).get("verdict") != "PASS":
        return 3
    rc, out, err = sh([PY, "-X", "utf8", str(SCRIPTS / "flow_check.py"), "--tid", parent,
                       "--parent", "--dir", str(W), "--repo", repo])
    print(out or err)
    if rc == 0:
        commit_ledger(repo, "integration")
        state_add(W, "integrate", parent, file_sha(W / "01_parent.md"))
    return rc


def cmd_status(a):
    W = Path(a.workdir).resolve()
    for d in sorted((W / "subtasks").glob("*")):
        if not d.is_dir():
            continue
        v = "-"
        if (d / "05_review.json").exists():
            try:
                v = json.loads((d / "05_review.json").read_text(encoding="utf-8")).get("verdict")
            except Exception:
                v = "?"
        print(d.name, "review=", v, "assert=", (d / "04_assert.log").exists())
    return 0


def _as_str_list(v):
    """toml 字段兼容：缺省/字符串/数组 → 非空字符串列表。"""
    if v is None:
        return []
    if isinstance(v, str):
        return [v.strip()] if v.strip() else []
    if isinstance(v, (list, tuple)):
        return [str(x).strip() for x in v if str(x).strip()]
    return []


def _csv_arg(v):
    return [x.strip() for x in str(v or "").split(",") if x.strip()]


def _allow_in_parent(child_p, parent_allow):
    import fnmatch
    c = str(child_p).replace("\\", "/").lower()
    for pp in parent_allow:
        p = str(pp).replace("\\", "/").lower()
        if c == p:
            return True
        if p.endswith("/") and c.startswith(p):
            return True
        if any(ch in p for ch in "*?[") and fnmatch.fnmatch(c, p):
            return True
    return False


def paper_lint(W):
    """任务单纸面自查：原话逐字引 / acceptance 全被 covers / allow / 必做测试或无测试理由。"""
    W = Path(W)
    problems = []
    try:
        orig = (W / "00_orig.txt").read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        orig = ""
    if not orig:
        problems.append("缺 00_orig.txt（主人原话）")
    try:
        parent_txt = (W / "01_parent.md").read_text(encoding="utf-8", errors="replace")
    except OSError:
        parent_txt = ""
    has_parent = bool(parent_txt.strip())
    if not has_parent:
        problems.append("缺 01_parent.md（父任务单）")
    elif orig and orig not in parent_txt:
        problems.append(f"01_parent.md 没有逐字引用原话（00_orig.txt）：{orig[:60]!r}")
    pd = load_toml(W / "01_parent.md") if has_parent else {}
    if has_parent and not pd:
        problems.append("父任务单缺 ```toml 块")
    parent_id = str(pd.get("id", "")).strip()
    if has_parent and not parent_id:
        problems.append("父任务单缺 id")
    acc_ids = []
    for x in (pd.get("acceptance") or []):
        if not isinstance(x, dict) or not str(x.get("id", "")).strip():
            problems.append(f"父 acceptance 条目缺 id: {x!r}")
            continue
        if not str(x.get("text", "")).strip():
            problems.append(f'父验收 {x["id"]} 缺 text')
        acc_ids.append(str(x["id"]).strip())
    if len(acc_ids) != len(set(acc_ids)):
        problems.append("父 acceptance id 有重复")
    if has_parent and not acc_ids:
        problems.append("父任务单没有 acceptance")
    pallow = _as_str_list(pd.get("allow"))
    if has_parent and not pallow:
        problems.append("父任务单没有 allow")
    if has_parent and not _as_str_list(pd.get("required_new_tests")) \
            and not str(pd.get("no_new_tests_reason", "")).strip():
        problems.append("父任务单没有 required_new_tests 也没有 no_new_tests_reason")

    kids = _child_tasks(W)
    if has_parent and not kids:
        problems.append("没有子任务单（subtasks/*/02_task.md）")
    covered = set()
    for D in kids:
        td = load_toml(D / "02_task.md")
        if not td:
            problems.append(f"{D.name} 缺 ```toml 块")
            continue
        cid = str(td.get("id", "")).strip() or D.name
        if parent_id and str(td.get("parent", "")).strip() != parent_id:
            problems.append(f"{cid} 的 parent={td.get('parent')!r} ≠ 父 id {parent_id!r}")
        covers = _as_str_list(td.get("covers"))
        if not covers:
            problems.append(f"{cid} 没有 covers")
        for c in covers:
            if c not in acc_ids:
                problems.append(f"{cid} covers 了不存在的验收 {c!r}")
            covered.add(c)
        allow = _as_str_list(td.get("allow"))
        if not allow:
            problems.append(f"{cid} 没有 allow")
        for ap in allow:
            if pallow and not _allow_in_parent(ap, pallow):
                problems.append(f"{cid} 的 allow {ap!r} 不在父 allow 里")
        if not _as_str_list(td.get("required_new_tests")) \
                and not str(td.get("no_new_tests_reason", "")).strip():
            problems.append(f"{cid} 没有 required_new_tests 也没有 no_new_tests_reason")
    for aid in acc_ids:
        if aid not in covered:
            problems.append(f"父验收 {aid} 没被任何子单 covers")
    return {"ok": not problems, "parent": parent_id, "acceptance": acc_ids,
            "children": [d.name for d in kids], "problems": problems}


def cmd_paper_lint(a):
    res = paper_lint(a.workdir)
    print("[paper-lint] %s" % ("PASS" if res["ok"] else "FAIL"))
    for p in res["problems"]:
        print("  - " + p)
    out = str(getattr(a, "out", "") or "").strip()
    if out:
        op = Path(out)
        op.parent.mkdir(parents=True, exist_ok=True)
        op.write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0 if res["ok"] else 1


def build_new_task(tid, parent="", covers=None, depends_on=None, allow=None,
                   required_new_tests=None, no_new_tests_reason=""):
    """生成任务单模板骨架（Markdown + ```toml）。"""
    tid = str(tid or "T-YYYYMMDD-01").strip()
    covers = list(covers or ["A1"])
    depends_on = list(depends_on or [])
    allow = list(allow or ["scripts/TODO.py"])
    tests = list(required_new_tests or [])
    reason = str(no_new_tests_reason or "").strip()
    lines = [
        f"# 子任务单 {tid}",
        "",
        "## 改什么",
        "- TODO：写清要改的文件和改动点。",
        "",
        "## 怎么验",
        "- `python -X utf8 -m pytest tests -q` 全过",
        "",
        "## 不动什么",
        "- 不改提示词、不动 golden",
        "",
        "```toml",
        f"id = {json.dumps(tid, ensure_ascii=False)}",
    ]
    if str(parent or "").strip():
        lines.append(f"parent = {json.dumps(str(parent).strip(), ensure_ascii=False)}")
    lines += [
        f"covers = {json.dumps(covers, ensure_ascii=False)}",
        f"depends_on = {json.dumps(depends_on, ensure_ascii=False)}",
        f"allow = {json.dumps(allow, ensure_ascii=False)}",
    ]
    if tests:
        lines.append(f"required_new_tests = {json.dumps(tests, ensure_ascii=False)}")
    else:
        lines.append("# 必做测试；确实不需要新测试时删掉下面一行并填 no_new_tests_reason")
        lines.append('# required_new_tests = ["tests/test_x.py::test_x"]')
        lines.append("no_new_tests_reason = "
                     f"{json.dumps(reason or 'TODO：为什么不需要新测试', ensure_ascii=False)}")
    lines.append("```")
    return "\n".join(lines) + "\n"


def cmd_new(a):
    W = str(getattr(a, "workdir", "") or "").strip()
    child = str(getattr(a, "child", "") or "").strip()
    out = str(getattr(a, "out", "") or "").strip()
    if out:
        target = Path(out).resolve()
    elif W and child:
        target = Path(W).resolve() / "subtasks" / child / "02_task.md"
    else:
        print("[sop] new 需要 --out <路径> 或 --workdir <W> --child <子id>")
        return 1
    if target.exists():
        print("[sop] 已存在，不覆盖:", target)
        return 1
    target.parent.mkdir(parents=True, exist_ok=True)
    text = build_new_task(
        getattr(a, "id", "") or child or "",
        parent=getattr(a, "parent", ""),
        covers=_csv_arg(getattr(a, "covers", "")),
        depends_on=_csv_arg(getattr(a, "depends_on", "")),
        allow=_csv_arg(getattr(a, "allow", "")),
        required_new_tests=_csv_arg(getattr(a, "tests", "")),
        no_new_tests_reason=getattr(a, "reason", ""),
    )
    target.write_text(text, encoding="utf-8")
    print("[sop] new task template ->", target)
    return 0


def _child_tasks(W):
    sub = Path(W) / "subtasks"
    if not sub.is_dir():
        return []
    return [d for d in sorted(sub.iterdir()) if d.is_dir() and (d / "02_task.md").exists()]


def _child_dir_from_args(W, a):
    cd = str(getattr(a, "child_dir", "") or "").strip()
    if cd:
        return Path(cd).resolve()
    child = str(getattr(a, "child", "") or "").strip()
    if child:
        return Path(W).resolve() / "subtasks" / child
    return None


def next_action(W, repo=""):
    """读 state/产物，给出下一步唯一合法动作（dict: action / command / reason）。

    只读，不改任何文件。顺序即调度官唯一允许推进的顺序：
    orig → kb → plan → confirm → parent-start →（逐个子单）child-orig →
    child-draft → start → exec-prompt → gate → commit → integrate → done。
    """
    W = Path(W).resolve()
    repo = str(repo or "").strip()
    orig = W / "00_orig.txt"
    try:
        orig_txt = orig.read_text(encoding="utf-8", errors="replace").strip() if orig.exists() else ""
    except OSError:
        orig_txt = ""
    if not orig_txt:
        return {"action": "orig",
                "command": with_env_prefix(f'python scripts/sop.py orig --workdir "{W}"'),
                "reason": "缺 00_orig.txt（主人原话，逐字）"}
    if not kb_ok(W):
        return {"action": "kb_lookup",
                "command": with_env_prefix(
                    f'python scripts/kb_lookup.py --query "<关键词>" --out "{W / "00_kb.md"}"'),
                "reason": "缺 00_kb.md（或为空）"}
    parent_md = W / "01_parent.md"
    if not parent_md.exists():
        return {"action": "write-parent", "command": f'写 "{parent_md}"',
                "reason": "缺父任务单 01_parent.md"}
    if (not is_pass_json(W / "03_parent_draft.json") or not is_pass_json(W / "03_plan_review.json")
            or not plan_fresh(W)):
        return {"action": "plan",
                "command": with_env_prefix(f'python scripts/sop.py plan --workdir "{W}"'),
                "reason": "父单审单/拆单审单缺 PASS 或已过期（父单已改）"}
    if not confirm_ok(W):
        try:
            import hashlib
            sha6 = hashlib.sha256(parent_md.read_bytes()).hexdigest()[:6]
        except OSError:
            sha6 = ""
        return {"action": "confirm",
                "command": with_env_prefix(
                    f'python scripts/sop.py confirm --workdir "{W}" '
                    f'--text "<主人确认原话>" --challenge {sha6}'),
                "reason": "缺 01_confirm.txt 或与当前父单 sha 不符"}
    parent_id = load_toml(parent_md).get("id", "parent")
    if repo and not tag_exists(repo, parent_id):
        return {"action": "parent-start",
                "command": with_env_prefix(
                    f'python scripts/assert.py --repo "{repo}" '
                    f'--task "{parent_md}" --start'),
                "reason": f"父单还没 assert --start（{parent_id} 无基线）"}
    children = _child_tasks(W)
    if not children:
        return {"action": "split",
                "command": f'写 "{W / "subtasks"}" 下的子任务单 02_task.md',
                "reason": "没有子任务单（subtasks/*/02_task.md）"}
    for D in children:
        td = load_toml(D / "02_task.md")
        tid = str(td.get("id", D.name))
        sha = file_sha(D / "02_task.md")
        if not (D / "01_orig.txt").exists():
            return {"action": "child-orig",
                    "command": f'写 "{D / "01_orig.txt"}"（子单原话片段）',
                    "reason": f"{D.name} 缺 01_orig.txt"}
        if not is_pass_json(D / "03_draft.json") or not draft_fresh(D):
            return {"action": "child-draft",
                    "command": with_env_prefix(
                        f'python scripts/sop.py child-draft --workdir "{W}" '
                        f'--child "{D.name}"'),
                    "reason": f"{D.name} 的子单审单缺 PASS 或已过期（子单已改）"}
        if not state_has(W, "start", tid, sha) or (repo and not tag_exists(repo, tid)):
            return {"action": "start",
                    "command": with_env_prefix(
                        f'python scripts/sop.py start --repo "{repo or "R"}" --child-dir "{D}"'),
                    "reason": f"{tid} 还没 start（先 start 再改代码）"}
        if not state_has(W, "gate", tid, sha):
            if (D / "05_review.json").exists() or state_has(W, "round", tid, sha):
                return {"action": "round2",
                        "command": with_env_prefix(
                            f'python scripts/sop.py exec-prompt --workdir "{W}" '
                            f'--child "{D.name}"'),
                        "reason": f"{tid} 上一轮未通过（assert FAIL / 复核 FLAG）→ 换模型返工后重跑 gate"}
            return {"action": "exec-prompt",
                    "command": with_env_prefix(
                        f'python scripts/sop.py exec-prompt --workdir "{W}" '
                        f'--child "{D.name}"'),
                    "reason": f"{tid} 已 start，等执行器按任务单改代码"}
        if not state_has(W, "commit", tid, sha):
            prep = with_env_prefix(
                f'python scripts/sop.py commit --prepare --repo "{repo or "R"}" '
                f'--child-dir "{D}"')
            appl = with_env_prefix(
                f'python scripts/sop.py commit --apply --repo "{repo or "R"}" '
                f'--child-dir "{D}"')
            return {"action": "commit",
                    "command": prep,
                    "steps": [
                        {"role": "调度", "command": prep},
                        {"role": "执行器", "command": appl},
                    ],
                    "reason": (f"{tid} 的 gate 已 PASS，还没提交：调度先跑 commit --prepare"
                               f"（只写 {COMMIT_MANIFEST}、不写仓库），"
                               f"再由执行器跑 commit --apply（只按清单 git add/commit、不写运行目录）")}
    if not state_has(W, "integrate", parent_id, file_sha(parent_md)):
        return {"action": "integrate",
                "command": with_env_prefix(
                    f'python scripts/sop.py integrate --repo "{repo or "R"}" --workdir "{W}"'),
                "reason": "所有子单已提交，还没做集成"}
    return {"action": "done", "command": "", "reason": "所有子单已提交且集成已通过"}


def cmd_next(a):
    act = next_action(a.workdir, getattr(a, "repo", "") or "")
    print(json.dumps(act, ensure_ascii=False))
    return 0


def ready_problems(W, D, repo=""):
    """执行前闸的全部条件；返回缺失/过期项列表（空 = 可以执行）。"""
    W = Path(W).resolve()
    D = Path(D).resolve()
    repo = str(repo or "").strip()
    probs = []
    parent_md = W / "01_parent.md"
    if not parent_md.exists():
        probs.append("缺 01_parent.md")
    if not is_pass_json(W / "03_parent_draft.json"):
        probs.append("父单审单 03_parent_draft.json 不是 PASS")
    if not is_pass_json(W / "03_plan_review.json"):
        probs.append("拆单审单 03_plan_review.json 不是 PASS")
    elif not plan_fresh(W):
        probs.append("03_plan_review.json 已过期（父单已改）→ 重跑 sop plan")
    if not confirm_ok(W):
        probs.append("缺 01_confirm.txt（或为空/与当前父单 sha 不符）→ 先让主人确认")
    task_md = D / "02_task.md"
    if not task_md.exists():
        probs.append(f"缺 {task_md}")
        return probs
    if not is_pass_json(D / "03_draft.json"):
        probs.append("子单审单 03_draft.json 不是 PASS")
    elif not draft_fresh(D):
        probs.append("03_draft.json 已过期（子单已改）→ 重跑 child-draft")
    tid = load_toml(task_md).get("id", D.name)
    if not state_has(W, "start", tid, file_sha(task_md)):
        probs.append(f"状态机缺 {tid} 的 start 成功记录（或 task_sha 不符）→ 先 sop start")
    if repo:
        if not tag_exists(repo, tid):
            probs.append(f"还没 assert --start（缺 state 基线 / tag dsh/{tid}-before）")
        ok, msg = parent_started(repo, task_md)
        if not ok:
            probs.append(msg)
    return probs


def cmd_ready(a):
    W = Path(a.workdir).resolve()
    D = _child_dir_from_args(W, a)
    if D is None:
        print("[sop] ready 需要 --child-dir <D> 或 --child <子id>")
        return 1
    probs = ready_problems(W, D, getattr(a, "repo", "") or "")
    if probs:
        for p in probs:
            print("[sop] NOT READY:", p)
        return 1
    print("[sop] READY:", load_toml(D / "02_task.md").get("id", D.name))
    return 0


def build_exec_prompt(W, D, repo=""):
    """固定执行器提示：任务单路径 + 按单做 / 不 commit / 回调度。"""
    W = Path(W).resolve()
    D = Path(D).resolve()
    td = load_toml(D / "02_task.md")
    allow = [str(x) for x in (td.get("allow") or [])]
    pre = env_prefix()
    lines = [
        "你是「执行器」，只负责按任务单改代码；不调度、不审自己、不提交。",
        "",
        f"任务单：{D / '02_task.md'}",
        f"原话：{D / '01_orig.txt'}",
        f"父单：{W / '01_parent.md'}",
    ]
    if str(repo or "").strip():
        lines.append(f"仓库：{Path(repo).resolve()}")
    if pre:
        lines.append(f"环境前缀（每条命令前都带上）：{pre.strip()}")
    lines += [
        "",
        "必须遵守：",
        "1. 按任务单做：只改任务单 allow 内的文件，不改任务单，不碰 allow 外任何文件。",
        "2. allow：" + (", ".join(allow) if allow else "(任务单未列 allow：禁止改动，直接回调度)"),
        "3. 不 git commit / git push；不跑 judge / assert / flow_check / sop gate / sop commit。",
        "4. 不自己审自己，不替调度做决定；任务单有歧义就停下回调度问，不要自行扩范围。",
        f"5. 改完跑任务单给的验证命令（默认：{pre}python -X utf8 -m pytest tests -q），如实记录结果。",
        "6. 完成后用 cross_session_reply 回调度：改了哪些文件 + 验证命令和结果 + 失败原因（如有）。",
    ]
    return "\n".join(lines) + "\n"


def cmd_exec_prompt(a):
    W = Path(a.workdir).resolve()
    D = _child_dir_from_args(W, a)
    if D is None or not (D / "02_task.md").exists():
        print("[sop] exec-prompt 需要存在的任务单：--child-dir <D> 或 --child <子id>")
        return 1
    text = build_exec_prompt(W, D, getattr(a, "repo", "") or "")
    out = str(getattr(a, "out", "") or "").strip()
    if out:
        op = Path(out).resolve()
        op.parent.mkdir(parents=True, exist_ok=True)
        op.write_text(text, encoding="utf-8")
    print(text, end="")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("preflight"); p.add_argument("--repo", required=True); p.add_argument("--workdir", required=True)
    p = sub.add_parser("orig"); p.add_argument("--workdir", required=True); p.add_argument("--out", default=""); p.add_argument("--session-file", default="")
    p = sub.add_parser("plan"); p.add_argument("--workdir", required=True); p.add_argument("--repo", default="")
    p = sub.add_parser("child-draft"); p.add_argument("--workdir", required=True); p.add_argument("--child", required=True); p.add_argument("--repo", default="")
    p = sub.add_parser("start"); p.add_argument("--repo", required=True); p.add_argument("--child-dir", required=True)
    p = sub.add_parser("gate"); p.add_argument("--repo", required=True); p.add_argument("--child-dir", required=True)
    p = sub.add_parser("commit"); p.add_argument("--repo", required=True); p.add_argument("--child-dir", required=True); p.add_argument("--message", default="")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--prepare", dest="mode", action="store_const", const="prepare",
                   help="只校验并把提交清单 06_commit.json（files/TREE_HASH/message）写进运行目录，不写仓库")
    g.add_argument("--apply", dest="mode", action="store_const", const="apply",
                   help="只按 06_commit.json 做 git add/commit（含 ledger），不写运行目录")
    p.set_defaults(mode="")
    p = sub.add_parser("integrate"); p.add_argument("--repo", required=True); p.add_argument("--workdir", required=True)
    p = sub.add_parser("status"); p.add_argument("--workdir", required=True)
    p = sub.add_parser("confirm"); p.add_argument("--workdir", required=True); p.add_argument("--text", required=True); p.add_argument("--challenge", default="")
    p = sub.add_parser("next"); p.add_argument("--workdir", required=True); p.add_argument("--repo", default="")
    p = sub.add_parser("ready"); p.add_argument("--workdir", required=True); p.add_argument("--repo", default="")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--child-dir", default="")
    g.add_argument("--child", default="")
    p = sub.add_parser("exec-prompt"); p.add_argument("--workdir", required=True); p.add_argument("--repo", default="")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--child-dir", default="")
    g.add_argument("--child", default="")
    p.add_argument("--out", default="")
    p = sub.add_parser("paper-lint"); p.add_argument("--workdir", required=True); p.add_argument("--out", default="")
    p = sub.add_parser("new"); p.add_argument("--workdir", default=""); p.add_argument("--child", default="")
    p.add_argument("--out", default=""); p.add_argument("--id", default=""); p.add_argument("--parent", default="")
    p.add_argument("--covers", default=""); p.add_argument("--depends-on", dest="depends_on", default="")
    p.add_argument("--allow", default=""); p.add_argument("--tests", default=""); p.add_argument("--reason", default="")
    a = ap.parse_args(argv)

    fn = {"preflight": cmd_preflight, "orig": cmd_orig, "plan": cmd_plan, "child-draft": cmd_child_draft,
          "start": cmd_start, "gate": cmd_gate, "commit": cmd_commit,
          "integrate": cmd_integrate, "status": cmd_status, "confirm": cmd_confirm,
          "next": cmd_next, "ready": cmd_ready, "exec-prompt": cmd_exec_prompt,
          "paper-lint": cmd_paper_lint, "new": cmd_new}[a.cmd]
    return fn(a)


if __name__ == "__main__":
    sys.exit(main())
