---
trigger: always_on
description: "The engineering loop this repository runs on: the eight stages, each gate's one-line check, the six standing rules, and the scope switch. Read before starting any work."
---

<!-- workflow:antigravity -->

# The loop

This is the part of `.workflow/WORKFLOW.md` you need on every turn. That file is the authority: it holds the full gate checklists, the stage detail and the failure procedure, and where the two disagree, it wins.

## Stages

| # | Stage | Artifact | Gate |
|---|---|---|---|
| 0 | Frame | `PROJECT.md` | G0 |
| 1 | Interrogate | `GLOSSARY.md`, `docs/adr/NNNN-*.md` | G1 |
| 2 | Ground | `docs/research/<slug>.md` | G2 |
| 3 | Specify | `.scratch/<feature>/spec.md` | G3 |
| 4 | Slice | `.scratch/<feature>/issues/NN-<slug>.md` | G4 |
| 5 | Build | commits and tests | G5 |
| 6 | Review | review report on the ticket | G6 |
| 7 | Ship | commit or PR body | G7 |
| 8 | Retro | changes to the environment | G8 |

Stages 0 to 4 run once per project or feature. Stages 5 to 8 repeat for every ticket. Stage 2 is conditional: skip it when nothing you are about to decide rests on an external fact you do not already know.

## Gates

- **G0 Frame**: `PROJECT.md` states the problem with no solution words in it, and the done-condition is checkable by someone who is not the author.
- **G1 Interrogate**: the question frontier is empty, every fact was looked up rather than asked, and every decision carries its reason and what would reverse it.
- **G2 Ground**: every load-bearing claim cites a primary source, or is marked unverified with what would verify it.
- **G3 Specify**: acceptance criteria are observable and each names how it is checked, the seams were confirmed before any test, and out of scope is not empty.
- **G4 Slice**: ticket 01 is a tracer bullet, every ticket is vertical, demoable and fits one session, and every `Blocked by` edge is real with no cycles.
- **G5 Build**: a test went red on the new behaviour first, typecheck and the full suite are green, and every acceptance criterion is ticked with its command and output.
- **G6 Review**: both axes ran, does the diff implement the spec and does it follow this repo's standards, and every finding is fixed or recorded with its reason.
- **G7 Ship**: the commit or PR body carries before/after evidence as output, the door call is made, and a one-way door names its rollback.
- **G8 Retro**: every item became a change to the environment or was dropped with a reason.

Check the gate mechanically before you move on: `./.workflow/scripts/gate-check.sh --stage <N>` from the project root. A gate that does not pass stops you. Report the gate id, what is missing, what you tried, and the smallest step that would unblock it, then wait. Do not narrow a gate to fit what you have.

## Standing rules

1. Evidence before hypothesis: no theory about a bug before one command goes red on it.
2. One decision, one home: a fact lives in one file and other files point at it.
3. No silent assumption: a gap is looked up, asked, or written down with what would break it.
4. Smallest reversible step: prefer the two-way door, and a one-way door needs a written reason.
5. Show, do not claim: paste the command and its output, not the conclusion.
6. Say what you skipped: every skipped stage, gate or check is named, with why.

## Scope switch

Pick the row that fits, and say which row you picked.

| Situation | Stages |
|---|---|
| Typo, rename, one-line fix | None. Do it, then state what changed and how you checked. |
| A change that fits one session in an existing project | 3 to 7. The ticket can be its own spec if it is small. |
| A new project, or a feature bigger than one session | 0 to 7, in order. |
| A question that needs runnable code to answer | A `spike` ticket: question first, throwaway branch, never merged, verdict recorded. |

## Before you start a stage

Read that stage in `.workflow/docs/loop.md`. It says why the stage exists and how it fails, which is how you notice a gate about to be rushed. Skills are plain documents at `.workflow/skills/<name>/SKILL.md`, and `/<skill-name>` loads one directly.
