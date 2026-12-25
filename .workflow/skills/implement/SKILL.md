---
name: implement
description: "Implement a piece of work based on a spec or set of tickets."
---

> **Adapted from** `mattpocock/skills` @ `688f28b1` (MIT). Reads the ticket from `.scratch/`, commits only when gate G5 passes, and records review findings on the ticket.

Implement the work described by the user in the spec or tickets.

If the user passes a ticket reference, read the file (and its spec, if any) under `.scratch/` and state its title before starting. If the reference is ambiguous, ask.

Follow `skills/tdd/SKILL.md` where possible, at the seams agreed in the spec.

Run typechecking regularly, single test files regularly, and the full test suite once at the end.

Once done, check gate G5 in `WORKFLOW.md`: red first, green now, every acceptance criterion ticked with its output. Then commit your work to the current branch.

Then follow `skills/code-review/SKILL.md` to review all commits made in this session. Record every finding on the ticket, fixed or accepted with a reason, and commit any fixes on top.
