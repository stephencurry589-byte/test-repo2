# .claude/hooks/pre_guard.py - PreToolUse on shell and file-edit tools.
# Exit 2 = the call does not happen. The one hook that BOTH Claude Code and Grok Build can block with.
#   irreversible / deny rules  -> hard-block in every mode (a force-push is never a false alarm), unless
#                                 harness.json sets "hard_rules": "observe" (pilot week 1: log would-block only)
#   protected / locked / contract -> mode-aware: observe logs "would-block", enforce blocks
# Hooks do not grant approvals. Irreversible verbs need David's explicit yes (~10 min expiry) through the
# host approval flow; the harness only refuses to let an agent do them on its own.
import os, re, sys
sys.dont_write_bytecode = True  # no __pycache__ in the repo
from common import (load_event, root_of, cfg, mode_of, tool_of, input_of, is_shell, is_edit, command_of,
                    path_of, rel_of, match_any, shell_write_targets, contract_problem, session, log, deny,
                    sid_of, client_of, shared_dir, read_json, write_json)

try:
    event = load_event()
    root = root_of(event)
    c = cfg(root)
    mode = mode_of(root, c)
    tool, args, sid, client = tool_of(event), input_of(event), sid_of(event), client_of(event)
    maintenance = os.environ.get("HARNESS_MAINTENANCE") == "1"  # set by a human when launching the client

    # compat probe: remember every distinct tool name once, so day-0 review can see real Grok tool names
    seen_path = os.path.join(shared_dir(root), "tools_seen.json")
    seen = read_json(seen_path, []) or []
    key = f"{client}:{tool}"
    if tool and key not in seen:
        write_json(seen_path, seen + [key])
        log(root, c, "pre-tool", "tool-seen", "info", [key], sid=sid, client=client)

    if is_shell(tool):
        cmd = command_of(args)
        for rule in c["irreversible"] + c["deny"]:
            if re.search(rule["pattern"], cmd, re.S):
                verb = rule.get("verb", "destructive")
                gate = "irreversible" if verb != "destructive" else "deny"
                if c.get("hard_rules", "deny") == "observe":  # pilot week 1: zero behaviour change, evidence only
                    log(root, c, "pre-tool", gate, "would-block", [verb, cmd[:160]], sid=sid, client=client)
                    break
                log(root, c, "pre-tool", gate, "blocked", [verb, cmd[:160]], sid=sid, client=client)
                deny(f"Blocked ({verb}): {rule['why']}. Irreversible verbs need David's explicit yes "
                     "(expires in ~10 min); stop and ask, do not retry another way.")
        if mode != "off":
            for target in shell_write_targets(cmd):
                rel = rel_of(root, target)
                hit = (None if maintenance else match_any(rel, c["locked"])) or \
                      (match_any(rel, c["protected"]) if os.path.exists(os.path.join(root, rel)) else None)
                if hit:
                    log(root, c, "pre-tool", "shell-write", "blocked" if mode == "enforce" else "would-block",
                        [rel, hit], sid=sid, client=client)
                    if mode == "enforce":
                        deny(f"Blocked: shell write to {rel} ({hit} is protected). Change the code, not the check.")

    if is_edit(tool) and mode != "off":
        rel = rel_of(root, path_of(args))
        s = session(root)
        problems = []
        hit = match_any(rel, c["locked"])
        if hit and maintenance:
            pass  # a human launched this session as a harness ticket (HARNESS_MAINTENANCE=1); contract does not apply
        elif hit:
            problems.append(("locked", f"{rel} is locked ({hit}); harness changes need a harness ticket"))
        elif os.path.exists(os.path.join(root, rel)) and match_any(rel, c["protected"]):
            problems.append(("protected", f"{rel} is protected ({match_any(rel, c['protected'])}). "
                             "Change the code, not the check. If the check itself is wrong, stop and tell the user."))
        else:
            msg = contract_problem(root, c, s, rel)
            if msg:
                problems.append(("contract", msg))
        for gate, msg in problems:
            log(root, c, "pre-tool", gate, "blocked" if mode == "enforce" else "would-block", [msg],
                sid=sid, client=client)
        if problems and mode == "enforce":
            deny("Blocked: " + problems[0][1])
    sys.exit(0)
except SystemExit:
    raise
except Exception as exc:  # fail open on a harness bug, but leave a trace (Grok: set failClosed once proven)
    try:
        log(root, c, "pre-tool", "hook", "error", [repr(exc)])
    except Exception:
        pass
    sys.exit(0)
