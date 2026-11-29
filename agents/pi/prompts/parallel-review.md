---
description: Two independent adversarial reviews with parent adjudication
argument-hint: "[target or focus] [autofix]"
---
Review target/focus: ${@:-current changes}

1. Resolve the supplied path, ref, URL, plan, or focus before review; treat arguments as scope, not shell commands. With no target, inspect current staged, unstaged, and relevant untracked changes. If the target is unavailable, ambiguous, or empty, report that rather than inventing scope. An explicit `autofix` control argument authorizes only accepted in-scope fixes; remove it from the target. Otherwise stay read-only unless fixes were already authorized.

2. This shortcut explicitly requests parallel review: launch exactly TWO independent read-only adversarial reviewers with `context: "fresh"`. Choose distinct risk angles from the actual change. Give both the approved requirements, exact target/cwd, change references and validation evidence, but neither the parent's conclusions nor the other's findings. They inspect source directly, challenge assumptions and report concrete current issues with severity, file/line evidence, impact, and a minimal correction (or no findings and coverage limits). For a diff review, findings must be caused or made reachable by that diff. Evidence, not severity, determines inclusion. Reviewers neither edit nor delegate; use read-only tool contracts, and keep runtime reports outside the source tree. Review the actual changed tree, not a new clean worktree that omits uncommitted changes.

3. The parent checks the evidence, resolves disagreements, and labels findings accepted, deferred, or rejected with reasons. Unapproved scope/product/architecture choices go to the user. Reviewer recommendations do not authorize edits or publication.

4. Route authorized accepted fixes to the ORIGINAL implementation worker. Preserve its latest run ID and inspect `children.list` or exact-ID `status`; use retained `action: "resume"` with `id` and `message`, or awaited workflow `runs.run` with `resume` and `task` (not `agent`). Resume restores stored context/contract into a continuation and may return a new run ID; track that ID and await completion. A completed child's queued `steer` alone does not resume it. Check the stored cwd/session and handoff: managed worktrees may already have been captured and removed. If writer context/worktree is unavailable or resume rejects, stop and escalate; do not silently launch a replacement fixer. With no prior worker, the parent may own tiny fixes or assign one worker for substantial fixes. Keep one writer per checkout.

5. Confirm focused validation and inspect the final changes. After non-trivial fixes, permit one fresh two-reviewer follow-up limited to accepted findings and their regression radius; then summarize or escalate remaining material issues. Report coverage, adjudication, fixes, validation, and residual risks. No automatic commit, push, PR, merge, or deployment.
