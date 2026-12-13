# .harness/check.py - the shift protocol as a command any agent (or human) can run.
#   python3 .harness/check.py                   -> "SHIFT OK" (exit 0) or the list of what is open (exit 1)
#   python3 .harness/check.py --status          -> shift notes, for tools that do not show SessionStart output
#   python3 .harness/check.py --begin F-001 --agent craig [--abandon]
#                                               -> fresh snapshot + claim ONE failing feature (LITE: contract first)
#   python3 .harness/check.py --record-review F-001 PASS|FAIL --reviewer tess [--note "..."]
#                                               -> evaluator verdict (APPROVED=PASS, REJECTED=FAIL); not the builder
#   python3 .harness/check.py --report [--json] -> the 3 observe-mode numbers from gate.log
# Claude Code runs the same shift check in stop_gate.py. In Grok Build, Stop is passive, so put this in /goal.
import argparse, json, os, sys, time
sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, ".claude", "hooks"))
from common import (cfg, mode_of, session, save_session, new_snapshot, shift_problems, shift_notes, read_json,
                    log, jsonl, reviews_path, git, now_iso, shared_dir)

ap = argparse.ArgumentParser()
ap.add_argument("--status", action="store_true")
ap.add_argument("--begin", metavar="FEATURE")
ap.add_argument("--agent", default="")
ap.add_argument("--abandon", action="store_true")
ap.add_argument("--record-review", nargs=2, metavar=("FEATURE", "VERDICT"))
ap.add_argument("--reviewer", default="")
ap.add_argument("--note", default="")
ap.add_argument("--report", action="store_true")
ap.add_argument("--json", action="store_true")
a = ap.parse_args()
c = cfg(ROOT)

def report():
    rows = jsonl(os.path.join(shared_dir(ROOT), "gate.log"))
    sessions = {r["session"] for r in rows if r.get("event") == "begin" and r.get("session")}
    flips = [r for r in rows if r.get("gate") == "verify" and r.get("outcome") == "flipped"]
    per = {}
    for r in flips:
        per[r.get("session")] = per.get(r.get("session"), 0) + 1
    reviews, first = jsonl(reviews_path(ROOT, c)), {}
    for r in reviews:
        first.setdefault(r.get("id"), r.get("verdict"))
    closers = {}
    for r in rows:
        if r.get("event") in ("stop", "check") and r.get("session") in sessions:
            closers[r["session"]] = r.get("outcome")
    let_through = sorted(s for s in sessions if closers.get(s, "no-close-event") != "pass")
    blocks = {}
    for r in rows:
        if r.get("outcome") in ("would-block", "blocked"):
            blocks[r.get("gate")] = blocks.get(r.get("gate"), 0) + 1
    out = {"mode": mode_of(ROOT, c), "shifts": len(sessions),
           "n1_features_per_shift": round(len(flips) / len(sessions), 2) if sessions else None,
           "n1_flips": len(flips), "n1_shifts_over_limit": sum(1 for v in per.values() if v > c["max_features_per_session"]),
           "n2_first_review_pass_rate": round(sum(1 for v in first.values() if v == "PASS") / len(first), 2) if first else None,
           "n2_features_reviewed": len(first),
           "n3_let_throughs": len(let_through), "n3_sessions_without_close_event": sum(1 for s in sessions if s not in closers),
           "n3_let_through_sessions": let_through, "would_block_by_gate": blocks}
    if a.json:
        print(json.dumps(out, indent=2))
        return
    print(f"HARNESS REPORT ({out['mode']} mode, {out['shifts']} claimed shifts)")
    print(f"1. features per shift:       {out['n1_features_per_shift']}  ({out['n1_flips']} flips; {out['n1_shifts_over_limit']} shifts over the limit)")
    print(f"2. first-review pass rate:   {out['n2_first_review_pass_rate']}  ({out['n2_features_reviewed']} features reviewed)")
    print(f"3. gate let-throughs:        {out['n3_let_throughs']} of {out['shifts']} shifts  "
          f"({out['n3_sessions_without_close_event']} with no close event)")
    print("would-block / blocked by gate:", blocks or "none")

if a.report:
    report(); sys.exit(0)

if a.begin:
    feats = read_json(os.path.join(ROOT, c["features"]), [])
    feat = next((f for f in feats if isinstance(f, dict) and f.get("id") == a.begin), None)
    if feat is None:
        sys.exit(f"no feature {a.begin} in {c['features']}")
    if feat.get("passes"):
        sys.exit(f"{a.begin} already passes. Pick a failing feature.")
    s = session(ROOT)
    if s.get("claim"):
        open_items = shift_problems(ROOT, c, s)
        if open_items and not a.abandon:
            print(f"Previous shift on {s['claim']} is still open:\n- " + "\n- ".join(m for _, m in open_items))
            print("Close it (python3 .harness/check.py must print SHIFT OK) or re-run with --abandon (logged).")
            sys.exit(1)
        if open_items:
            log(ROOT, c, "begin", "shift", "abandoned", [f"{s['claim']}: " + "; ".join(m for _, m in open_items)])
    snap = new_snapshot(ROOT, c, sid=s.get("id", "") if not s.get("claim") else "", client=s.get("client", ""),
                        agent=a.agent, claim=a.begin)
    save_session(ROOT, snap)
    log(ROOT, c, "begin", "shift", "claimed", [a.agent], feature=a.begin)
    if not (feat.get("contract") or {}).get("allowed_paths"):
        print(f"WARNING: {a.begin} has no contract.allowed_paths; edits will log would-block (zero contract = zero code).")
    print(shift_notes(ROOT, c))
    sys.exit(0)

if a.record_review:
    fid, verdict = a.record_review[0], a.record_review[1].upper()
    verdict = {"APPROVED": "PASS", "REJECTED": "FAIL"}.get(verdict, verdict)
    if verdict not in ("PASS", "FAIL") or not a.reviewer:
        sys.exit("usage: check.py --record-review <id> PASS|FAIL --reviewer <name> [--note ...]")
    s = session(ROOT)
    if s.get("agent") and a.reviewer.lower() == s["agent"].lower():
        log(ROOT, c, "review", "review", "self-review-refused", [a.reviewer], feature=fid)
        sys.exit("REFUSED: the builder never grades itself. A different reviewer must record this verdict.")
    row = {"id": fid, "verdict": verdict, "reviewer": a.reviewer, "note": a.note[:300], "ts": time.time(),
           "iso": now_iso(), "head": git(ROOT, "rev-parse", "HEAD")}
    os.makedirs(os.path.dirname(reviews_path(ROOT, c)), exist_ok=True)
    with open(reviews_path(ROOT, c), "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    log(ROOT, c, "review", "review", verdict.lower(), [a.reviewer], feature=fid)
    print(f"{fid}: review {verdict} recorded from {a.reviewer}")
    sys.exit(0)

if a.status:
    print(shift_notes(ROOT, c))
    sys.exit(0)

missing = shift_problems(ROOT, c)
if missing:
    log(ROOT, c, "check", "check", "would-block", [m for _, m in missing])
    print("SHIFT OPEN:\n- " + "\n- ".join(f"[{g}] {m}" for g, m in missing))
    sys.exit(1)
log(ROOT, c, "check", "check", "pass")
print("SHIFT OK")
