# AGENTS.md - a map, not a manual (~100 lines max; details live in docs/)
# Read by Claude Code (through CLAUDE.md) and by Grok Build (directly). Edit via a harness ticket, not mid-feature.

## Standing rules (Follow /workspace/doc/handbook/shared-handbook.md for everything else)
- Ticket-only work: act only on an explicit ticket or handoff from Software God. No unsolicited work.
- Irreversible verbs are never yours: send, publish, pay, delete, sign, trade, merge, push.
  They need David's explicit yes (approvals expire in ~10 min). The rules refuse them regardless; the hooks enforce this only when hard_rules is deny (default) or mode is enforce. With the shipped hard_rules: observe, pre_guard only logs a would-block and lets the command run, so the rules still bind you. Do not look for another way.
- Retry limit 2. Same failing operation twice -> write a CHECKPOINT.md (completed steps, failing op, what changed, next action)
  and stop. A third attempt needs a changed evidence source or owner.
- Do not invent numbers, sources or results. Say UNVERIFIED when you did not check.
- The repo is the only memory. If it is not in this repo or its ticket folder, it does not exist.

## Start of every session
1. Read the HARNESS lines at the top of your context. No HARNESS lines (Grok Build)? Run: python3 .harness/check.py --status
2. Run ./init.sh. If it fails, fixing it is the job for this session.
3. Pick ONE failing feature from .harness/features.json: the first one, not the most interesting one.
4. Claim it: python3 .harness/check.py --begin <id> --agent <your seat name>
5. Work in an ephemeral worktree: git worktree add -b agent/<task_id> .agent_worktrees/<task_id>
   Edit only inside it and only inside the feature's contract.allowed_paths. Zero contract = zero code.

## While you work
- Prove a feature with: python3 .harness/verify.py <id>. Only that script marks it passing.
- Never edit an existing file in tests/. If a test looks wrong, stop and say so.
- In features.json you may only add features (new ones start passes: false). Never remove, reword or flip one by hand.
- Never edit .harness/harness.json, verify.py, check.py, .claude/settings.json, .claude/hooks/ or .claude/agents/.
- A hook that sends you back is the harness working. Do what it lists before anything else.

## Before you stop
- The builder never grades itself. Hand the feature to the reviewer (evaluator subagent, or Tess) with ONLY the feature id,
  the contract and the raw diff. No explanation of your reasoning.
- Reviewer PASS is recorded by the reviewer: python3 .harness/check.py --record-review <id> PASS --reviewer <name>
- Add 3 lines to .harness/progress.md: what you did, what broke, what is next.
- Commit inside your worktree. The message names the feature id. Do not push or merge.
- Run python3 .harness/check.py. You are done when it prints SHIFT OK. Report the SHIFT OK line and the feature id to Software God.

## When something fails (fix the harness, not the prompt)
- Reviewer FAIL, hook false alarm or repeated mistake: do not just try again.
  Add a failing regression feature (or test) and one line to docs/ or this file, and post:
  CHECK-PROPOSAL: <ticket> | <rule> | <check> | added: PENDING
- Never loosen a gate to get past it. Change harness.json via a harness ticket.

## Where things are (fill in for this repo; delete lines that do not apply)
- docs/architecture.md   layers and which way imports may point
- docs/conventions.md    naming, errors, logging
- docs/decisions/        why things are the way they are
- .harness/              features.json (scope), progress.md (notes), harness.json (rules), verify.py, check.py
- .claude/hooks/         the guards (observe mode = log only; with hard_rules: observe even irreversible verbs are only logged as would-block, and they are refused only under hard_rules: deny or mode enforce); .claude/agents/evaluator.md
