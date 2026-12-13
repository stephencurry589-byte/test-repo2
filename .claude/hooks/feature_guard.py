# .claude/hooks/feature_guard.py - PostToolUse on file-edit tools.
# The moment the agent touches features.json, compare it with the session snapshot.
# Claude Code acts on the "block". Grok Build only logs it (PostToolUse is passive there);
# verify.py, stop_gate.py and check.py still catch the same edit before the shift can close.
import json, os, sys
sys.dont_write_bytecode = True  # no __pycache__ in the repo
from common import (load_event, root_of, cfg, mode_of, session, feature_problems, log, input_of, path_of,
                    sid_of, client_of)

try:
    event = load_event()
    root = root_of(event)
    c = cfg(root)
    mode = mode_of(root, c)
    if mode == "off":
        sys.exit(0)
    path = path_of(input_of(event))
    if not path or os.path.realpath(os.path.join(root, path)) != os.path.realpath(os.path.join(root, c["features"])):
        sys.exit(0)
    s = session(root)
    problems, _ = feature_problems(root, c, s.get("features", []), s.get("started", 0))
    if not problems:
        sys.exit(0)
    msgs = [m for _, m in problems]
    client = client_of(event)
    passive = client == "grok"
    outcome = "blocked" if (mode == "enforce" and not passive) else "would-block"
    log(root, c, "post-tool", "feature_guard", outcome, msgs, sid=sid_of(event), client=client)
    if outcome == "blocked":
        print(json.dumps({"decision": "block",
                          "reason": "features.json edit rejected:\n- " + "\n- ".join(msgs) +
                                    "\nRevert it with: git checkout -- " + c["features"]}))
except SystemExit:
    raise
except Exception as exc:
    try:
        log(root, c, "post-tool", "hook", "error", [repr(exc)])
    except Exception:
        pass
    sys.exit(0)
