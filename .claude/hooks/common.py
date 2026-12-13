# .claude/hooks/common.py - shared helpers for every hook, verify.py and check.py.
# Adapted from the @0xkvro harness for the Whole CoS eng desk (TKT-2026-12-13-HARNESS).
# Reads BOTH event formats: Claude Code (snake_case) and Grok Build (camelCase).
# Rules live here once, so the hooks and .harness/check.py share one definition of "done".
import json, os, re, shlex, subprocess, sys, time
from datetime import datetime, timedelta, timezone
sys.dont_write_bytecode = True  # no __pycache__ in the repo

TZ = timezone(timedelta(hours=8))  # Asia/Taipei - handbook: every timestamp is Asia/Taipei

DEFAULTS = {
    "mode": "observe",
    "features": ".harness/features.json",
    "progress": ".harness/progress.md",
    "evidence": ".harness/evidence.jsonl",
    "reviews": ".harness/reviews.jsonl",
    "max_features_per_session": 1,
    "hard_rules": "deny",  # "observe" = log would-block for irreversible/deny rules instead of blocking (pilot week 1)
    "require_review": True,
    "enforce_approval_file": ".harness/ENFORCE-YES.md",
    "always_allowed": [".harness/progress.md", ".harness/features.json"],
    "protected": [], "locked": [], "irreversible": [], "deny": [],
    "weak_verify": [r"^\s*$", r"^\s*(true|:|exit\s+0)\s*$", r"^\s*echo\b[^|;&]*$", r"\|\|\s*(true|:)\s*$"],
}

# ---------- event parsing (Claude snake_case + Grok camelCase) ----------
def load_event():
    try:
        raw = sys.stdin.read()
        e = json.loads(raw) if raw.strip() else {}
    except (OSError, ValueError):
        e = {}
    return e if isinstance(e, dict) else {}

def pick(e, *keys):
    for k in keys:
        v = e.get(k)
        if v not in (None, ""):
            return v
    return None

def client_of(e):
    if any(k in e for k in ("toolName", "toolInput", "hookEventName", "workspaceRoot", "sessionId")) \
            or os.environ.get("GROK_HOOK_EVENT"):
        return "grok"
    if any(k in e for k in ("tool_name", "tool_input", "hook_event_name", "session_id")):
        return "claude"
    return "unknown"

def event_name(e): return pick(e, "hook_event_name", "hookEventName") or os.environ.get("GROK_HOOK_EVENT", "")
def sid_of(e): return pick(e, "session_id", "sessionId") or os.environ.get("GROK_SESSION_ID", "")
def stop_active(e): return bool(pick(e, "stop_hook_active", "stopHookActive"))
def tool_of(e): return pick(e, "tool_name", "toolName") or ""

def input_of(e):
    v = pick(e, "tool_input", "toolInput")
    return v if isinstance(v, dict) else {}

def root_of(e):
    return (os.environ.get("CLAUDE_PROJECT_DIR") or os.environ.get("GROK_WORKSPACE_ROOT")
            or pick(e, "workspaceRoot", "cwd") or os.getcwd())

def is_shell(tool): return bool(re.search(r"bash|powershell|shell|exec|command|terminal", tool, re.I))
def is_edit(tool): return bool(re.search(r"write|edit|create|patch|replace|notebook", tool, re.I))
def command_of(args): return str(args.get("command") or args.get("cmd") or args.get("script") or "")
def path_of(args):
    return str(args.get("file_path") or args.get("filePath") or args.get("path")
               or args.get("notebook_path") or args.get("target_file") or "")

# ---------- files, git, time ----------
def now_iso(): return datetime.now(TZ).isoformat(timespec="seconds")

def read_json(path, default=None):
    try:
        return json.load(open(path, encoding="utf-8-sig"))
    except (OSError, ValueError):
        return default

def write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)

def git(root, *args):
    try:
        r = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, timeout=20)
        return r.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""

_MAIN = {}
def main_root(root):
    """Main checkout of the repo. Inside a .agent_worktrees/<id> worktree this is the parent checkout,
    so gate.log / evidence / reviews outlive 'git worktree remove' (LITE rule: worktrees are ephemeral)."""
    if root not in _MAIN:
        common = git(root, "rev-parse", "--git-common-dir")
        p = os.path.abspath(os.path.join(root, common)) if common else ""
        _MAIN[root] = os.path.dirname(p) if p and os.path.basename(p) == ".git" else root
    return _MAIN[root]

def shared_dir(root):
    d = os.path.join(main_root(root), ".harness")
    return d if os.path.isdir(d) else os.path.join(root, ".harness")

def cfg(root):
    c = read_json(os.path.join(root, ".harness", "harness.json"))
    if not isinstance(c, dict):
        return {**DEFAULTS, "mode": "off"}  # no harness.json = harness not installed = hooks do nothing
    return {**DEFAULTS, **c}

def enforce_approved(root, c):
    try:
        t = open(os.path.join(root, c["enforce_approval_file"]), encoding="utf-8").read()
    except OSError:
        return False
    return bool(re.search(r"(?im)^DAVID-YES:\s*\S+", t))

def mode_of(root, c):
    """enforce only counts when a human wrote DAVID-YES: <ref> into the approval file (needs David's explicit yes)."""
    m = c.get("mode", "observe")
    if m not in ("off", "observe", "enforce"):
        return "observe"
    if m == "enforce" and not enforce_approved(root, c):
        return "observe"
    return m

# ---------- session snapshot ----------
def sess_path(root): return os.path.join(root, ".harness", ".session.json")
def session(root): return read_json(sess_path(root), {}) or {}
def save_session(root, s): write_json(sess_path(root), s)

def new_snapshot(root, c, sid="", client="", agent="", claim=None):
    feats = read_json(os.path.join(root, c["features"]), [])
    return {"id": sid or "s-" + str(int(time.time())), "started": time.time(), "started_iso": now_iso(),
            "head": git(root, "rev-parse", "HEAD"), "branch": git(root, "rev-parse", "--abbrev-ref", "HEAD"),
            "client": client, "agent": agent, "claim": claim,
            "features": feats if isinstance(feats, list) else []}

# ---------- gate.log (JSON lines; one row per gate decision) ----------
def log(root, c, event, gate, outcome, detail=None, sid="", client="", feature=None):
    s = session(root)
    row = {"ts": now_iso(), "session": s.get("id") or sid, "client": client or s.get("client", ""),
           "event": event, "gate": gate, "mode": mode_of(root, c), "outcome": outcome,
           "feature": feature or s.get("claim"), "detail": detail or [], "root": os.path.basename(root)}
    try:
        d = shared_dir(root)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "gate.log"), "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError:
        pass

def jsonl(path):
    rows = []
    try:
        for line in open(path, encoding="utf-8"):
            try:
                rows.append(json.loads(line))
            except ValueError:
                pass
    except OSError:
        pass
    return rows

def evidence_path(root, c): return os.path.join(shared_dir(root), os.path.basename(c["evidence"]))
def reviews_path(root, c): return os.path.join(shared_dir(root), os.path.basename(c["reviews"]))

def evidence_since(root, c, since):
    me = os.path.realpath(root)
    return {e["id"] for e in jsonl(evidence_path(root, c))
            if e.get("exit") == 0 and e.get("ts", 0) >= since and e.get("root", me) == me and "id" in e}

def review_pass(root, c, fid, since, builder):
    for r in jsonl(reviews_path(root, c)):
        if (r.get("id") == fid and r.get("verdict") == "PASS" and r.get("ts", 0) >= since
                and r.get("reviewer") and r.get("reviewer", "").lower() != (builder or "").lower()):
            return True
    return False

# ---------- globs ----------
def glob_re(pat):
    out, i = "", 0
    while i < len(pat):
        if pat.startswith("**/", i): out += "(?:.*/)?"; i += 3; continue
        if pat.startswith("**", i): out += ".*"; i += 2; continue
        ch = pat[i]
        out += "[^/]*" if ch == "*" else "[^/]" if ch == "?" else re.escape(ch)
        i += 1
    return re.compile("^" + out + "$")

def match_any(rel, pats):
    return next((p for p in pats if glob_re(p).match(rel)), None)

def rel_of(root, path):
    p = path if os.path.isabs(path) else os.path.join(root, path)
    return os.path.relpath(os.path.realpath(p), os.path.realpath(root)).replace("\\", "/")

def outside_root(rel): return rel == ".." or rel.startswith("../")

# ---------- shell write targets (best effort; see 'what it cannot do') ----------
_WRITERS = {"tee", "mv", "cp", "rm", "truncate", "install", "touch", "ln"}

def shell_write_targets(cmd):
    try:
        lex = shlex.shlex(cmd, posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        toks = list(lex)
    except ValueError:
        return []
    segs, seg = [], []
    for t in toks:
        if t and all(ch in "|&;()" for ch in t):
            segs.append(seg); seg = []
        else:
            seg.append(t)
    segs.append(seg)
    out = []
    for seg in segs:
        for i, t in enumerate(seg):
            if re.fullmatch(r"\d*>>?", t) and i + 1 < len(seg):
                out.append(seg[i + 1])
        words = [w for w in seg if not re.fullmatch(r"\w+=.*", w)]
        if not words:
            continue
        cmd0 = os.path.basename(words[0])
        args = [a for a in words[1:] if not a.startswith("-") and not re.fullmatch(r"\d*>>?", a)]
        if cmd0 in _WRITERS:
            out += args
        elif cmd0 == "sed" and any(a.startswith("-i") for a in words[1:]):
            out += args[1:]
        elif cmd0 == "git" and len(words) > 1 and words[1] in ("checkout", "restore", "apply", "rm", "mv"):
            out += args[1:]
    return out

# ---------- feature integrity ----------
def weak_verify(c, cmd):
    cmd = (cmd or "").strip()
    return (not cmd) or any(re.search(p, cmd) for p in c["weak_verify"])

def feature_problems(root, c, snap, since):
    """Compare features.json now with the session snapshot. Returns ([(gate, msg)], flipped_ids)."""
    now = read_json(os.path.join(root, c["features"]))
    if not isinstance(now, list):
        return [("features", "features.json is missing or not valid JSON")], []
    before = {f["id"]: f for f in snap if isinstance(f, dict) and "id" in f}
    after, problems, flipped = {}, [], []
    for f in now:
        if not isinstance(f, dict) or "id" not in f:
            problems.append(("features", "a features.json entry has no id")); continue
        if f["id"] in after:
            problems.append(("features", f"duplicate feature id {f['id']}"))
        after[f["id"]] = f
    for fid in before:
        if fid not in after:
            problems.append(("features", f"{fid} was removed from features.json"))
    for fid, f in after.items():
        old = before.get(fid)
        if old is None:  # new features may be added, but must be well formed and start failing
            missing = [k for k in ("description", "steps", "verify", "passes") if k not in f]
            if missing:
                problems.append(("features", f"new feature {fid} lacks {', '.join(missing)}"))
            if f.get("passes"):
                problems.append(("features", f"new feature {fid} was added already passing"))
            if weak_verify(c, f.get("verify")):
                problems.append(("features", f"new feature {fid} has a weak verify command (must fail until the work exists)"))
            continue
        changed = [k for k in set(old) | set(f) if k != "passes" and old.get(k) != f.get(k)]
        if changed:
            problems.append(("features", f"{fid}: only 'passes' may change, but {', '.join(sorted(changed))} changed"))
        if not old.get("passes") and f.get("passes"):
            flipped.append(fid)
    proven = evidence_since(root, c, since)
    for fid in flipped:
        if fid not in proven:
            problems.append(("features", f"{fid} marked passing with no passing run of .harness/verify.py {fid}"))
    return problems, flipped

def dirty_tree(root): return git(root, "status", "--porcelain")

def shift_problems(root, c, s=None):
    """Everything that must be true before a shift may end -> [(gate, message)].
    Used by stop_gate.py (Claude Code) and check.py (any agent; the /goal condition in Grok Build)."""
    s = s if s is not None else session(root)
    dirty = dirty_tree(root)
    if not s:
        return [("session", "no session snapshot (SessionStart hook did not run or is not trusted): "
                 "run python3 .harness/check.py --begin <feature id>")] if dirty else []
    started = s.get("started", 0)
    probs, flipped = feature_problems(root, c, s.get("features", []), started)
    moved = bool(s.get("head")) and git(root, "rev-parse", "HEAD") != s.get("head")
    worked = bool(dirty or moved or flipped)
    claim = s.get("claim")
    if worked and not claim:
        probs.append(("claim", "no feature claimed this shift: run python3 .harness/check.py --begin <feature id>"))
    if claim and any(f != claim for f in flipped):
        probs.append(("claim", f"flipped {', '.join(flipped)} but this shift claimed {claim}"))
    if len(flipped) > c["max_features_per_session"]:
        probs.append(("one-feature", f"{len(flipped)} features flipped this session ({', '.join(flipped)}); "
                      f"the limit is {c['max_features_per_session']}"))
    if c.get("require_review"):
        for fid in flipped:
            if not review_pass(root, c, fid, started, s.get("agent", "")):
                probs.append(("review", f"{fid} passes verify.py but has no PASS from a different reviewer "
                              "(evaluator records it with check.py --record-review)"))
    if worked:
        try:
            noted = os.path.getmtime(os.path.join(root, c["progress"])) >= started
        except OSError:
            noted = False
        if not noted:
            probs.append(("note", f"no note added to {c['progress']} this session"))
        if dirty:
            probs.append(("commit", "uncommitted changes: commit them with a message that names the feature"))
        elif moved and claim and claim not in git(root, "log", "--format=%s", f"{s['head']}..HEAD"):
            probs.append(("commit", f"no commit message names {claim}"))
    return probs

def shift_notes(root, c):
    s = session(root)
    feats = read_json(os.path.join(root, c["features"]), [])
    feats = feats if isinstance(feats, list) else []
    done = [f for f in feats if f.get("passes")]
    todo = [f for f in feats if not f.get("passes")]
    try:
        tail = open(os.path.join(root, c["progress"]), encoding="utf-8").read().strip().splitlines()[-12:]
    except OSError:
        tail = ["(no progress notes yet)"]
    lines = [f"HARNESS ({mode_of(root, c)} mode): {len(done)}/{len(feats)} features passing."]
    if s.get("claim"):
        lines.append(f"This shift is claimed for {s['claim']}. Stay inside its contract.allowed_paths.")
    elif todo:
        lines += [f"Next failing feature: {todo[0]['id']} - {todo[0]['description']}",
                  f"Claim it: python3 .harness/check.py --begin {todo[0]['id']} --agent <your name>"]
    lines += ["Prove it with: python3 .harness/verify.py <id> (only this script may mark it passing).",
              "Work on ONE feature this session. Run ./init.sh first. Never run an irreversible verb "
              "(send, publish, pay, delete, sign, trade, merge, push) - David's explicit yes only.",
              "Before you stop: reviewer PASS, a note in " + c["progress"] + ", commit, "
              "and python3 .harness/check.py must print SHIFT OK.",
              "Last commits:", git(root, "log", "--oneline", "-5") or "(none)", "Last progress notes:", *tail]
    return "\n".join(lines)

# ---------- contract (LITE rule 1: zero contract = zero code) ----------
def contract_problem(root, c, s, rel):
    if outside_root(rel):
        return f"{rel} is outside the repo/worktree"
    if match_any(rel, c["always_allowed"]):
        return None
    claim = s.get("claim")
    if not claim:
        return "no feature claimed: run python3 .harness/check.py --begin <id> (contract before code)"
    feat = next((f for f in s.get("features", []) if isinstance(f, dict) and f.get("id") == claim), {})
    allowed = (feat.get("contract") or {}).get("allowed_paths") or []
    if not allowed:
        return f"{claim} has no contract.allowed_paths (zero contract = zero code)"
    if not match_any(rel, allowed):
        return f"{rel} is outside {claim} contract.allowed_paths {allowed}"
    return None

# ---------- hook responses ----------
def deny(reason):
    """PreToolUse deny that both clients honour: exit 2 + stderr (Claude Code) and JSON deny (Grok Build)."""
    print(json.dumps({"decision": "deny", "reason": reason}))
    print(reason, file=sys.stderr)
    sys.exit(2)
