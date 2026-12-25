# The loop on a real project

The first project this workflow will run on: a text-to-SQL agent over a Postgres schema written by hand, modelled on a crowd-investing platform, with a hand-written question set and a measured eval harness. Below is what each stage actually produces there, and where the loop is thin.

This is a worked example, not a template. Copy the shape, not the content.

## Stage 0: Frame

`PROJECT.md`, filled:

```markdown
## Problem

A backend engineer asked a question about a payments database ("how much did we
refund in October, per currency, on campaigns that later failed?") has two
options: write the SQL by hand, or paste the schema into a chat window and hope.
The second one produces SQL that looks right, runs, and is wrong: it drops the
partial refunds, joins the wrong currency column, and reports a number nobody
can audit.

## Invariants

- Every answer is produced by SQL that actually ran, and the SQL is shown.
- A question the system cannot answer produces a refusal, never a guess.
- Every published number is reproducible from the repo with one command.

## Non-goals

- Not a benchmark, and no claim to beat one.
- Not multi-database. Postgres only, one schema.
- No fine-tuning. Prompting and retrieval only.
- No UI beyond a CLI. The artifact is the number, not the chat window.

## Done

`docker compose up` runs the eval over the frozen question set and prints:
execution accuracy, the share of wrong answers caught by the verifier, cost per
question, p95 latency, and a failure taxonomy with one example per class.
A stranger can reproduce all five numbers without asking me anything.

## Constraints

Three weeks of evenings. Under $10 of API credit. Every line defensible in an
interview, which rules out any component I cannot explain.
```

The gate holds here: no library is named in the problem, the done-condition is five numbers a stranger can reproduce, and the non-goals each rule out something tempting (a benchmark claim, a UI, fine-tuning).

## Stage 1: Interrogate

The frontier, in one round, each with a recommended answer:

1. **What counts as correct?** Recommended: the result set matches the hand-checked result set, column names and order ignored. Not "the SQL looks similar".
2. **What does the verifier do when it is unsure?** Recommended: refuse. A refusal is a wrong answer you can measure; a confident wrong number is the thing the project exists to prevent.
3. **Is the question set frozen before the first run?** Recommended: yes. Questions added after seeing results are how evals lie.
4. **Which baseline first?** Recommended: the whole schema in the prompt, no retrieval, no verifier. Every later number is a delta against it.
5. **How much of Connecteur360 is modelled?** Recommended: five tables, not twenty. Campaigns, investments, payments, refunds, kyc_states. Enough for a partial refund and a pending KYC to be expressible.
6. **Do the data get dirty on purpose?** Recommended: yes: partial refunds, a KYC pending on an investor who already paid, one campaign that failed after collecting.

Decision 4 is the one that earns the interview. It is a decision about what the project is for, it is hard to reverse once the harness is built around it, and a reader would otherwise assume the opposite.

The glossary picks up the words the questions force: **Campaign**, **Investment**, **Refund** (partial or full), **KYC state**, **Currency**. Each gets its `_Avoid_` list, so the schema and the questions stop drifting apart.

## Stage 2: Ground

Thin. Postgres semantics are checkable in minutes and the schema is his own. The one thing that needs real grounding is the ground truth itself: for each question, the expected result has to be produced by SQL he wrote and read, not by the agent. That is not research, it is work, and it belongs in the eval ticket.

## Stage 3: Specify

Three seams, confirmed before any test:

- **`ask(question) -> Answer`**, where `Answer` is SQL plus rows plus a verdict. Everything the eval measures crosses this seam, so tests live here and nowhere else.
- **`evaluate(questions, ask) -> Report`**. The harness is pure given a question set and a function; that is what makes it testable without an API key.
- **The model call**, behind one adapter with a recorded-response fake, so the eval runs offline and costs nothing in CI.

Out of scope: a UI, multi-turn conversation, schema migration, any second database.

The line that makes the design falsifiable: "wrong if the baseline already scores above 85% execution accuracy, because then the retrieval work has nothing to win."

## Stage 4: Slice

- **01** Tracer bullet: schema in the prompt, one model call, SQL executed read-only with a statement timeout, 20 questions, accuracy printed. Ugly, end to end, and it produces the first number.
- **02** The frozen set: 150 to 200 questions with hand-verified answers, and the harness that scores them.
- **03** Retrieval: table and column selection, measured as a delta against 01.
- **04** The verifier: a second pass that can refuse, measured as the share of wrong answers it catches and the good answers it kills.
- **05** Cost and latency: tokens, dollars, p95, and the cheap wins that do not cost accuracy.
- **06** The failure taxonomy and the README that publishes the numbers.

Ticket 02 is blocked by 01, and everything else is blocked by 02, because a delta against nothing is not a number.

## Stages 5 to 8

Build is ordinary: a red test at the `ask` seam before the code, the harness tested against three questions whose answers he typed by hand. Review checks the diff against the spec, which here means one question: does this change move a published number, and is the movement recorded?

Ship is the README: before and after per ticket, with the command that produced each number.

Retro, most likely finding: the question set is the bottleneck, and nothing in the environment protects it. The fix is a check, not a resolution: a script that fails if any question file lacks a hand-written expected answer.

## Where the loop is thin here

- **Stage 0** is one sitting, and it is the most valuable hour of the project, because "what counts as correct" is the whole thing.
- **Stage 1** is two rounds, not five. The frontier is small and the decisions are sharp.
- **Stage 2** collapses to nothing except the ground truth.
- **Stage 3** is half a page. The spec's value here is the seams, not the prose.
- **Stages 5 to 8** carry the project. Six tickets, each one number.

If a stage here would be ceremony, it is 2. Skip it and say so in the spec.
