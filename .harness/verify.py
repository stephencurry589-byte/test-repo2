# .harness/verify.py - the ONLY thing allowed to mark a feature as passing.
#   python3 .harness/verify.py F-003
# Runs the feature's own verify command, logs the result to evidence.jsonl, flips "passes" only on exit 0.
# The agent's job is to make the check pass, never to say that it did.
import json, os, subprocess, sys, time
sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # the repo or worktree this file lives in
sys.path.insert(0, os.path.join(ROOT, ".claude", "hooks"))
from common import cfg, mode_of, read_json, evidence_path, git, now_iso, log, weak_verify, write_json

c = cfg(ROOT)
fpath = os.path.join(ROOT, c["features"])
features = read_json(fpath)
if not isinstance(features, list):
    sys.exit(f"{c['features']} is missing or not valid JSON")
if len(sys.argv) != 2:
    sys.exit("usage: python3 .harness/verify.py <feature id>")
fid = sys.argv[1]
feat = next((f for f in features if f.get("id") == fid), None)
if feat is None:
    sys.exit(f"no feature {fid} in {c['features']}")
if weak_verify(c, feat.get("verify")):
    log(ROOT, c, "verify", "verify", "weak-refused", [fid], feature=fid)
    print(f"{fid}: REFUSED - the verify command is empty or trivially true; fix the feature, not the gate")
    sys.exit(3)

try:
    run = subprocess.run(feat["verify"], shell=True, cwd=ROOT, capture_output=True, text=True, timeout=900)
    code, out = run.returncode, (run.stdout + run.stderr)[-1500:]
except subprocess.TimeoutExpired:
    code, out = 124, "timed out after 900s"

row = {"id": fid, "cmd": feat["verify"], "exit": code, "ts": time.time(), "iso": now_iso(),
       "root": os.path.realpath(ROOT), "head": git(ROOT, "rev-parse", "HEAD"),
       "dirty": bool(git(ROOT, "status", "--porcelain")), "tail": out[-300:]}
os.makedirs(os.path.dirname(evidence_path(ROOT, c)), exist_ok=True)
with open(evidence_path(ROOT, c), "a", encoding="utf-8") as ev:
    ev.write(json.dumps(row, ensure_ascii=False) + "\n")

if code == 0 and not feat.get("passes"):
    feat["passes"] = True
    write_json(fpath, features)
    log(ROOT, c, "verify", "verify", "flipped", [f"exit {code}"], feature=fid)
elif code == 0:
    log(ROOT, c, "verify", "verify", "pass-again", [f"exit {code}"], feature=fid)
else:
    log(ROOT, c, "verify", "verify", "regression" if feat.get("passes") else "fail", [f"exit {code}"], feature=fid)

print(f"{fid}: {'PASS' if code == 0 else 'FAIL'} (exit {code})")
if code != 0:
    print(out[-1500:])
    if feat.get("passes"):
        print(f"REGRESSION: {fid} was passing. Fix the code; do not edit the check.")
sys.exit(0 if code == 0 else 1)
