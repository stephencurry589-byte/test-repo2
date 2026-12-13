# .claude/hooks/session_start.py - SessionStart.
# Takes the snapshot every other check compares against, then hands the agent the shift notes.
# Claude Code: stdout is injected into context. Grok Build: the hook runs but its stdout is ignored,
# so AGENTS.md tells the agent to run "python3 .harness/check.py --status" / "--begin" as step 1.
import sys
sys.dont_write_bytecode = True  # no __pycache__ in the repo
from common import (load_event, root_of, cfg, mode_of, pick, sid_of, client_of, session, save_session,
                    new_snapshot, shift_problems, shift_notes, log)

try:
    event = load_event()
    root = root_of(event)
    c = cfg(root)
    if mode_of(root, c) == "off":
        sys.exit(0)
    src, sid, client = pick(event, "source"), sid_of(event), client_of(event)
    s = session(root)
    # New session or /clear: fresh snapshot. Resume or compact: keep the one we have (no baseline reset).
    fresh = (not s) or src in ("startup", "clear") or (src is None and sid and s.get("id") != sid)
    if fresh:
        if s.get("claim") and shift_problems(root, c, s):
            log(root, c, "session-start", "shift", "abandoned",
                [f"previous shift on {s['claim']} was still open"], sid=sid, client=client)
        save_session(root, new_snapshot(root, c, sid=sid, client=client))
    log(root, c, "session-start", "snapshot", "fresh" if fresh else "kept", [str(src)], sid=sid, client=client)
    print(shift_notes(root, c))
except SystemExit:
    raise
except Exception as exc:  # a broken hook must never wedge the session
    try:
        log(root, c, "session-start", "hook", "error", [repr(exc)])
    except Exception:
        pass
    sys.exit(0)
