# The loop in depth

`WORKFLOW.md` holds the stages and the gates. This file holds the reasoning: why each stage exists, what it produces, and how it fails. Read the stage you are in, not the whole file.

## Why a loop at all

Four ideas, each of which turns into a stage.

**A wrong answer costs more than a slow one.** Code written against a misunderstood problem is not half-done work, it is negative work: it has to be read, doubted, and removed. So the loop spends its first four stages making the problem cheap to be wrong about, and only then writes code.

**Understanding is testable.** "I understand what you want" is a feeling. A restatement the user can contradict, a glossary term they can correct, a list of non-goals they can add to: those are checks. Every stage 0 to 4 artifact exists so the user can disagree with it in one reading.

**Every claim is either evidence or a hypothesis.** "It should work", "the docs say", "this library handles it" are hypotheses. A run, a quoted line of source, a cited page are evidence. The loop's job is to keep the two labelled, because an agent that mixes them produces work that reads confident and is wrong.

**Decisions decay.** Your context dies at the end of every session. Anything held only in context is gone by tomorrow, and the next session re-derives it, differently. So a decision is written with its reason and what would reverse it, and it lives in exactly one file.

The rigour the user asked for is these four, applied without exception. The gates are where they bite.

---

## Stage 0: Frame

**For.** The most expensive failure is a well-built answer to the wrong question. Frame states the question in terms that can be wrong.

**Artifact.** `PROJECT.md`, from `templates/PROJECT.md`: problem, invariants, non-goals, done-condition, constraints.

**How it fails.** The problem statement quietly contains the solution ("we need a RAG pipeline over our docs"), so no later stage can question it. Or the done-condition is unobservable ("works well"), so nothing can be checked. Or the non-goals list is empty, which means the scope is unbounded and every later session will invent work.

**How to do it.** Write the problem as a user's sentence: who is stuck, doing what, and what it costs them today. Then the invariants: what is true of any correct answer, in one line each, each falsifiable. Then the non-goals, each one something you would otherwise build. Then the done-condition, as something a stranger could check without asking you.

**Thin when.** Never for a project. For a small change in an existing project, `PROJECT.md` already exists and this stage does not run again.

---

## Stage 1: Interrogate

**For.** Alignment, before anything is written. The user knows things you cannot look up: what they actually want, what they will not accept, what they have already tried. Those are decisions. Everything else is a lookup, and lookups are yours.

**Artifact.** `GLOSSARY.md` and `docs/adr/`, plus the answers that will shape the spec.

**How it fails.** A round of questions that are really lookups wastes the user's attention and teaches you nothing. A question that depends on an unanswered question produces an answer you have to throw away. A decision that is agreed and not written down is re-litigated next session, differently.

**How to do it.** `skills/grilling/` is the discipline: map the decisions as a tree, ask the whole frontier in one round, give your recommended answer with each question, wait, recompute. `skills/domain-modeling/` runs alongside it: challenge terms that conflict with the glossary, sharpen vague ones, invent edge-case scenarios, and write the glossary and ADRs the moment they settle.

An ADR is worth writing only when the decision is hard to reverse, surprising without context, and the result of a real trade-off. Anything else is a note, and notes belong in the spec.

**Thin when.** A change whose decisions are all settled by the spec's own acceptance criteria. Then the frontier is one question: "is this the behaviour you want?" Ask it, record the answer.

---

## Stage 2: Ground

**For.** Agents confabulate APIs, versions, defaults and prices, and do it fluently. Any decision that rests on an external fact is a decision resting on nothing until the fact is checked.

**Artifact.** `docs/research/<slug>.md`, one file per question, each claim with its source.

**How it fails.** A summary of a blog post that summarised the docs. A claim about a version you remember rather than read. A citation to a page that does not say what the note says it says.

**How to do it.** `skills/research/`: primary sources only, official docs, source code, specs, first-party APIs, or output you ran. Follow every claim back to the source that owns it. Where the source is silent, write that it is silent.

**Thin when.** The stack is one you have used in this project and the fact is checkable in a minute. Then check it in a minute and put the line in the spec. Do not build a research file for it.

---

## Stage 3: Specify

**For.** A spec is the contract the review will be judged against. Without it, stage 6 has nothing to compare the diff to, and "done" becomes an opinion.

**Artifact.** `.scratch/<feature>/spec.md`, from `templates/SPEC.md`.

**How it fails.** User stories written from the code's side ("the endpoint returns JSON") rather than the user's. Acceptance criteria nobody can check. A seam chosen after the tests were written, which is not a seam but a description of the code. An empty out-of-scope section, which means scope was never bounded.

**How to do it.** `skills/to-spec/`. Problem, solution, numbered user stories, implementation decisions, testing decisions (name the seams and get them confirmed before any test exists), out of scope, and one line on what would make this design wrong. That last line is the intellectual honesty of the document: a spec that cannot be wrong is a wish.

**Thin when.** The change is small enough that the ticket carries the whole spec. Then the ticket body is the spec, and the gate still applies to it.

---

## Stage 4: Slice

**For.** Work that cannot be finished in one session is work whose end you cannot see. Slices make progress observable and give each session a stopping point that is genuinely done.

**Artifact.** One file per ticket under `.scratch/<feature>/issues/`, from `templates/TICKET.md`.

**How it fails.** Horizontal slices ("add the schema", then "write the API", then "wire the UI"): nothing is demoable until the last one, so nothing is verified until the last one. Tickets sized by hope. Blocking edges that are wishes, so the first session stalls on work that was never needed.

**How to do it.** `skills/to-tickets/`. Ticket 01 is a tracer bullet: the thinnest end-to-end path, ugly but real, so the shape of the whole is visible immediately. Every later ticket is vertical, demoable alone, and fits one session. Blocking edges are real dependencies, not sequence. Wide refactors are the exception: they sequence as expand, migrate in batches, contract.

**Thin when.** Never. A single ticket is still a slice, and it still needs its acceptance criteria.

---

## Stage 5: Build

**For.** Feedback is the speed limit. A test that goes red first is the only cheap proof that the test can fail, and a test that cannot fail proves nothing.

**Artifact.** Commits, tests, and a checked-off ticket.

**How it fails.** Tests written after the code, which describe what the code does rather than what was asked. Tests that recompute the expected value the way the implementation does, so they pass by construction. Mocks of your own modules, so the test proves the mock. A ticket closed on "it works" with no output.

**How to do it.** `skills/implement/` for the session shape, `skills/tdd/` for the loop and for what a good test is, `skills/codebase-design/` when the shape of a module is the question, `skills/diagnosing-bugs/` the moment something breaks in a way you cannot explain.

**Thin when.** Never. This is the stage the others exist to protect.

---

## Stage 6: Review

**For.** The agent that wrote the code is the worst judge of it: it has already decided the code is right. Review is a separate pass with a different question.

**Artifact.** The review report, recorded on the ticket.

**How it fails.** One axis only. Code that follows every standard but implements the wrong thing passes, or code that does exactly what was asked but breaks the repo's conventions passes. Also: findings left as suggestions, which is the same as not finding them.

**How to do it.** `skills/code-review/`: two axes, spec conformance and standards plus a fixed smell baseline, reported separately. Every finding ends fixed or accepted with a reason on the ticket. There is no third state.

**Thin when.** A one-line change still gets a read of the diff against the ticket. That is the whole review, and it takes a minute.

---

## Stage 7: Ship

**For.** A change is not shipped until someone else can tell it works without running it. The commit or PR body is that someone else's only evidence.

**Artifact.** The commit or PR body, from `templates/PR.md`.

**How it fails.** A summary that restates the diff. Evidence that is a claim. No statement of what happens if this is wrong.

**How to do it.** The smallest visual that makes the change clear (a call tree, a diff sketch, a file tree), before/after evidence as output, and the door call: one-way or two-way, with the blast radius.

**Thin when.** A solo repo with no PR flow: the commit message carries it, in the same three parts, in three lines.

---

## Stage 8: Retro

**For.** Every mistake is either a one-off or a gap in the environment. The retro is where a gap becomes a check, so the same mistake cannot happen twice.

**Artifact.** Changes to the environment: a check, a standard, a pointer, a tool.

**How it fails.** A retro that produces feelings ("be more careful") instead of files. A rule where a check would do: rules get skimmed, checks run.

**How to do it.** `skills/retro/`: read the session, find where navigation, checks, standards or tooling would have caught it, present candidates most severe first. A mechanical mistake (a banned import, a missing migration, a forgotten test run) becomes a deterministic check. Only judgement calls become written standards.

**Thin when.** The session went cleanly. Then the retro is one line: nothing to change.
