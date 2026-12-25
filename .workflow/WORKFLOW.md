# WORKFLOW

The process for this repository. It governs *how* work happens. The user governs *what* work happens. Where this file and your default habit disagree about process, this file wins.

One engineer works here, alone, with you. No team, no triage rota, no second reviewer. Every rule below is sized for that.

Paths: `docs/`, `skills/`, `templates/` and `scripts/` are relative to this file's directory (`.workflow/` in a project). Artifacts (`PROJECT.md`, `GLOSSARY.md`, `.scratch/`, `docs/adr/` in the project) are relative to the project root. `scripts/` below means this file's `scripts/`.

## Start here

1. Read `PROJECT.md` if it exists. If it does not, you are at stage 0.
2. Find the stage you are in, from the table. Read that stage in `docs/loop.md` before starting it.
3. Run the stage. Produce its artifact. Check the gate mechanically with `scripts/gate-check.sh --stage <N>` (from the project root: `./.workflow/scripts/gate-check.sh`), which reports any artifact still holding a template placeholder.
4. A gate that does not pass stops you. Report it (see *When a gate cannot pass*). Do not move on.

## The loop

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

## The gates

A gate is a check, not a feeling. Each item below is answerable with a file and a command, and you can show it.

### G0 Frame

- [ ] `PROJECT.md` states the problem with no solution words in it: no library, no architecture, no "we will build".
- [ ] The done-condition is observable by someone who is not the author: a command, a number, a page, a demo.
- [ ] At least one non-goal is named, and it is something you would otherwise be tempted to build.
- [ ] Every invariant is falsifiable: you can say what would break it.
- [ ] The constraints are the real ones: time, money, stack, what the user refuses to do.

### G1 Interrogate

- [ ] The frontier is empty: every question whose prerequisites are settled has been asked and answered. See `skills/grilling/`.
- [ ] Every fact you could look up, you looked up. The user answers decisions, never lookups.
- [ ] Every settled decision is written down at the moment it settles, in `GLOSSARY.md` for a term, in `docs/adr/` for a decision that is hard to reverse, surprising without context, and the result of a real trade-off.
- [ ] Every decision carries its reason and what would reverse it. A decision without a reversal condition is a preference, and you should say so.
- [ ] You did not answer a question on the user's behalf.

### G2 Ground

- [ ] Every load-bearing claim in the spec cites a primary source: official docs, source code, a spec, or output you ran yourself.
- [ ] Anything you could not verify is labelled unverified, with what would verify it.
- [ ] No claim rests on your memory of a library, a version, an API shape, or a price.

### G3 Specify

- [ ] Problem and solution are stated from the user's side.
- [ ] Acceptance criteria are observable, and each names how it is checked.
- [ ] The seams you will test at are named and confirmed with the user before any test is written. See `skills/tdd/`.
- [ ] Out of scope is not empty.
- [ ] One line says what would make this design wrong.
- [ ] There are no file paths or code snippets in the spec, except where a snippet encodes a decision more precisely than prose can.

### G4 Slice

- [ ] Ticket 01 is a tracer bullet: a thin path that reaches every layer it touches and can be demoed.
- [ ] Every ticket is vertical, not a layer, and demoable on its own.
- [ ] Every ticket fits one session. If it does not, split it.
- [ ] Every `Blocked by` edge is real, and the graph has no cycles.
- [ ] No ticket says "add the schema" or "write the UI". A ticket says what becomes true.

### G5 Build

- [ ] A test went red on the new behaviour before the implementation existed. The failing run is in the transcript or the commit message.
- [ ] The test asserts behaviour through a confirmed seam, not internals, and its expected value comes from somewhere other than the code under test.
- [ ] Typecheck and the full suite are green at the end of the ticket.
- [ ] Every acceptance criterion on the ticket is checked off with its evidence: the command and the output, not the claim.
- [ ] Debugging followed `skills/diagnosing-bugs/`: a red loop first, then hypotheses.

### G6 Review

- [ ] Both axes ran: does the diff implement the spec, and does it follow this repo's standards plus the smell baseline in `skills/code-review/`.
- [ ] Every finding is fixed, or recorded on the ticket with the reason it is accepted.
- [ ] Nothing is left in "worth considering later".

### G7 Ship

- [ ] The commit or PR body carries before/after evidence that the change works, as output, not as a claim.
- [ ] The merge danger is called: one-way or two-way door, and the blast radius.
- [ ] A one-way door names its rollback, or has an ADR.

### G8 Retro

- [ ] Every item is either a committed change to the environment (a check, a standard, a pointer, a tool) or dropped with a reason.
- [ ] A mistake a check could have caught became a check, not a rule.

## Standing rules

These hold at every stage. They are the reason the stages exist.

1. **Evidence before hypothesis.** For any bug or surprise, build one command that goes red on it before you form a theory. No red loop, no theory.
2. **One decision, one home.** A fact lives in exactly one file, and other files point at it. Duplicated truth drifts, and you will follow the stale copy.
3. **No silent assumption.** A gap is looked up, asked, or written down as an assumption with what would break it. It is never quietly filled.
4. **Smallest reversible step.** Prefer the two-way door. A one-way door needs a written reason before you cross it.
5. **Show, do not claim.** "Tests pass" is a claim. The command and its output are evidence. When you report, the evidence is what you paste.
6. **Say what you skipped.** Every skipped stage, gate or check is named, with why. A silent skip is the failure this file exists to prevent.

## Scope switch

Not every change earns the full loop. Pick the row that fits, and say which row you picked.

| Situation | Stages |
|---|---|
| Typo, rename, one-line fix | None. Do it, then state what changed and how you checked. |
| A change that fits one session in an existing project | 3 to 7. The ticket can be its own spec if it is small. |
| A new project, or a feature bigger than one session | 0 to 7, in order. |
| A question that needs runnable code to answer | A ticket marked `spike`: the question written first, throwaway code on a `spike/<name>` branch, never merged, the answer and the verdict recorded in the ticket. |

## When a gate cannot pass

Stop. Report, in this order:

1. The gate, by id.
2. What is missing, concretely.
3. What you tried.
4. The smallest step that would unblock it, and who owns that step.

Then wait. Do not narrow the gate to fit what you have, and do not proceed on a guess.

## Session hygiene

- One ticket per session. Start from the ticket and its spec, not from the previous ticket's context.
- When a session ends mid-ticket, leave the ticket file as the handoff: what is done, what is next, what you learned that the file does not say.
- Never carry a decision in your context only. If it matters, it is in a file.

## Pointers

| Need | Read |
|---|---|
| Why a stage exists, how it fails | `docs/loop.md` |
| The interview discipline | `skills/grilling/SKILL.md` |
| Terms, glossary, ADRs | `skills/domain-modeling/SKILL.md` |
| Primary-source research | `skills/research/SKILL.md` |
| Spec shape | `skills/to-spec/SKILL.md`, `templates/SPEC.md` |
| Ticket shape, vertical slices, wide refactors | `skills/to-tickets/SKILL.md`, `templates/TICKET.md` |
| Building, test-first | `skills/implement/SKILL.md`, `skills/tdd/SKILL.md` |
| Module shape, seams | `skills/codebase-design/SKILL.md` |
| Review axes | `skills/code-review/SKILL.md` |
| Hard bugs | `skills/diagnosing-bugs/SKILL.md` |
| Improving the environment | `skills/retro/SKILL.md` |
| Writing a file an agent reads | `skills/writing-for-agents/SKILL.md` |
