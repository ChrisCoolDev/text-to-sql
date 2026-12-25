# Any other agent

Two cases. Pick one.

## The agent can read files

Paste this at the start of the session:

```text
This repository uses an engineering workflow at .workflow/WORKFLOW.md.
Read it now, then read docs/loop.md for the stage you are in.
Work only within the stage and gate it names: produce the artifact, check the gate,
and stop and report if a gate cannot pass. Do not skip a gate without saying so.
```

## The agent cannot read files

Paste the whole block below. It is the loop without the detail: enough to keep an agent honest in a chat window, and it loses the skills, which are where the discipline lives.

```text
Work in this order, and do not advance past a step until its check passes.

0. FRAME. Before any code, write: the problem in the user's words with no solution in it;
   what is true of any correct answer, each with what would break it; at least one non-goal;
   a done-condition a stranger could check.
   CHECK: no library or architecture named in the problem, non-goals not empty.

1. INTERROGATE. Ask every question whose prerequisites are settled, all in one round,
   each with your recommended answer. Look facts up yourself; never ask the user for
   something you could find. Write each settled decision down with its reason and what
   would reverse it.
   CHECK: no question left that you could ask now, no fact asked of the user.

2. GROUND. Any claim about an external library, API, version or price is checked against
   a primary source, or labelled unverified.

3. SPECIFY. Problem, solution, numbered user stories, decisions, the interfaces you will
   test at (confirmed with the user before any test), out of scope, and one line on what
   would make the design wrong.

4. SLICE. Break it into tickets that each cut end to end and can be demoed alone, each
   small enough for one session. The first one is the thinnest possible end-to-end path.

5. BUILD, one ticket at a time. Write the test first and show it failing. Then the
   smallest code that passes. Typecheck and the full suite green before you commit.
   Tick each acceptance criterion with the command and output that proves it.

6. REVIEW. Two passes, reported separately: does the diff do what the spec asked, and
   does it follow the repo's standards. Every finding is fixed or accepted with a reason.
   There is no third state.

7. SHIP. The commit message carries before/after evidence as output, and says whether
   this is a one-way or two-way door and what it touches.

8. RETRO. Each mistake becomes a check, or is dropped with a reason.

Standing rules: evidence before hypothesis (no theory about a bug before one command goes
red on it); one home per decision; no silent assumption (look it up, ask, or write it down
with what would break it); smallest reversible step; show output instead of claiming;
say what you skipped.
```
