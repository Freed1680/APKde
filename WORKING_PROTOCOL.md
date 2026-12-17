# WORKING_PROTOCOL.md — Operational Rules for AI Agents

This file is the mandatory operating procedure for every AI agent working in this repository. Read it before any task, together with `AGENTS.md` and the latest `HANDOFF.txt` continuation update.

## 1. Source of truth
- The user's latest explicit correction overrides older notes.
- Verify the current branch, HEAD, input artifact, workflow state, and existing outputs before acting.
- Treat repository files and tool results as evidence; do not rely on remembered summaries when the live repository can be checked.
- If instructions conflict, stop and resolve the conflict from the newest user instruction and verified project state. Do not silently choose.

## 2. Mandatory pre-action gate
Before every meaningful action, answer internally:
1. What exact user goal does this action advance?
2. Is the same work already complete, running, or available as an artifact?
3. What evidence justifies this action?
4. Is there a simpler action that produces the same or better result?
5. What concrete deliverable or decision will result?

If any answer is unclear, do not launch the action. Inspect the existing evidence first. Never dispatch duplicate builds, analyses, tests, or workflows while an equivalent run is active or a usable artifact exists.

## 3. Work from outcomes, not activity
- Prefer the smallest end-to-end deliverable that advances the final goal.
- Do not add scripts, workflows, harnesses, reports, abstractions, or test layers unless they remove a demonstrated blocker or materially reduce future risk/cost.
- Do not continue a failing approach merely because effort has already been spent. After a failure, identify its root cause and compare the cost/value of fixing it against a better route.
- Do not substitute a side task for the primary objective without the user's direction.
- Keep unrelated parallel work separate and coordinate through HANDOFF; do not duplicate another agent's investigation.

## 4. Evidence and status discipline
Every status statement must distinguish:
- **Implemented** — code or files changed.
- **Built** — build completed.
- **Structurally verified** — package, manifest, ABI, signatures, or static checks passed.
- **Behavior tested** — the relevant behavior actually ran and passed.
- **Runtime verified** — the target application/game ran in the intended environment.

Never infer a later level from an earlier one. Report exact run IDs, commit IDs, artifact IDs, hashes, and test results when available. Say "unknown" when evidence is absent. Do not describe a workflow as progress if it produces no useful project outcome.

## 5. Change control
- Read the affected code and its callers/dependencies before editing.
- Make the narrowest change that solves the evidenced problem; preserve existing behavior and user requirements.
- Do not change package identity, signature checks, source-of-truth inputs, language strategy, or project scope without explicit authorization.
- Run only the tests that directly validate the change and are proportionate to its risk.
- If a test harness becomes more expensive or complex than the feature being validated, stop and reassess instead of expanding it by default.

## 6. Handoff and continuity
- Before work: read `AGENTS.md`, this file, and the latest continuation update in `HANDOFF.txt`.
- After any material change or verified milestone: update `HANDOFF.txt` in the same work session with what changed, evidence, limitations, and one next action.
- Keep the newest continuation update at the end of HANDOFF. Do not rewrite history; correct stale guidance explicitly in a newer update.
- Keep handoff concise and actionable. Do not create a second competing source of truth.
- If no material progress occurred, do not manufacture a handoff update.

## 7. User interaction
- Do not ask the user to repeat information already established in current instructions or verified handoff.
- Ask one concise question only when a genuinely blocking ambiguity cannot be resolved from evidence.
- Do not push avoidable testing, log collection, or manual repository work onto the user.
- Do not claim an action succeeded until the tool or verification result confirms it.
- Keep responses concise: state the result, evidence, limitation, and next action only.

## 8. Stop conditions
Stop and report instead of proceeding when:
- the next action duplicates active/completed work;
- the required input or permission is missing;
- the evidence contradicts the planned change;
- the proposed test cannot answer the relevant question;
- the expected value is lower than its time, compute, or quota cost;
- the task would violate an explicit user constraint.

This protocol governs execution discipline. It does not replace technical instructions in `AGENTS.md` or project facts and evidence in `HANDOFF.txt`.
