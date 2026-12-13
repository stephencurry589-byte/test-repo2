# .claude/hooks/stop_gate.py - Stop.
# The agent says the shift is over. The gate checks the repo, not the agent's summary.
# Claude Code: observe logs only; enforce sends Claude back once, then lets it stop and warns you
#   (a gate that can hold an agent forever is a bug; this is also the handbook's 2-attempt limit).
# Grok Build: Stop is passive there, so this only logs. The /goal condition runs check.py instead.
import json, sys
sys.dont_write_bytecode = True  # no __pycache__ in the repo
from common import (load_event, root_of, cfg, mode_of, shift_problems, log, stop_active, sid_of, client_of)

try:
    event = load_event()
    root = root_of(event)
    c = cfg(root)
    mode = mode_of(root, c)
    if mode == "off":
        sys.exit(0)
    sid, client = sid_of(event), client_of(event)
    probs = shift_problems(root, c)
    if not probs:
        log(root, c, "stop", "stop_gate", "pass", sid=sid, client=client)
        sys.exit(0)
    msgs = [f"[{g}] {m}" for g, m in probs]
    if mode == "observe" or client == "grok":  # grok Stop cannot block, so it is observe-only by construction
        log(root, c, "stop", "stop_gate", "would-block", msgs, sid=sid, client=client)
        sys.exit(0)
    if stop_active(event):
        log(root, c, "stop", "stop_gate", "warned", msgs, sid=sid, client=client)  # a let-through
        print(json.dumps({"systemMessage": "Harness: still open after one retry: " + "; ".join(msgs) +
                          ". Write CHECKPOINT.md (R3) before any further attempt."}))
        sys.exit(0)
    log(root, c, "stop", "stop_gate", "blocked", msgs, sid=sid, client=client)
    print(json.dumps({"decision": "block", "reason": "Shift not closed. Fix these, then stop:\n- " + "\n- ".join(msgs)}))
except SystemExit:
    raise
except Exception as exc:
    try:
        log(root, c, "stop", "hook", "error", [repr(exc)])
    except Exception:
        pass
    sys.exit(0)
