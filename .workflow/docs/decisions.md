# What was kept, dropped, and adapted

Source: [mattpocock/skills](https://github.com/mattpocock/skills) at commit `688f28b1`, 2026-12-23, MIT. That repository holds 39 `SKILL.md` files across four buckets. Twelve are here.

The bar each one had to clear: it enforces something a gate can check, and it survives being used by one engineer working alone with one agent. Anything that only pays off across a team, a triage rota, or an issue-tracker service was dropped, and the reason is written below.

## Kept

| Skill | What it enforces | Stage |
|---|---|---|
| `grilling` | Decisions asked in dependency order, one round at a time, with a recommended answer attached, and facts looked up rather than asked | 1 |
| `domain-modeling` | One word per concept, an `_Avoid_` list, and ADRs only when a decision is hard to reverse, surprising, and a real trade-off | 1 |
| `research` | Primary sources, each claim traced to the source that owns it | 2 |
| `to-spec` | A spec the review can be judged against: user stories, seams confirmed before tests, non-empty out-of-scope | 3 |
| `to-tickets` | Tracer-bullet vertical slices with real blocking edges, each sized to one session | 4 |
| `implement` | The session shape: fetch the ticket, build it test-first, review before commit | 5 |
| `tdd` | Red before green, one slice at a time, and a concrete definition of a test that cannot fail | 5 |
| `diagnosing-bugs` | A tight red loop before any theory, then ranked falsifiable hypotheses | 5 |
| `code-review` | Two axes reported separately, so passing one cannot mask failing the other, plus a fixed smell baseline | 6 |
| `retro` | Mechanical mistakes become checks, judgement calls become standards | 8 |
| `codebase-design` | Deep modules, seams, and the deletion test, as the vocabulary a design argument needs | 5, 6 |
| `writing-for-agents` | How to write a file an agent follows: pointers, completion criteria, no-ops, pruning | whenever you edit `WORKFLOW.md` |

## Dropped

**Routers and compositions.** These exist because a human cannot remember twenty slash commands. `WORKFLOW.md` is the router now, and it is a file the agent reads rather than a menu the human types.

- `ask-matt` - a map of the other skills; the loop is that map, in order.
- `grill-me` - a wrapper that calls `grilling`.
- `grill-with-docs` - a two-line composition of `grilling` and `domain-modeling`; stage 1 runs both.
- `setup-matt-pocock-skills` - configures tracker, labels and doc layout once per repo; `scripts/init.sh` writes that layout, with no questions to answer.

**Team-shaped.** These assume several humans, inbound strangers, or a graph of parallel agents.

- `triage` - a state machine for issues you did not write. There are no strangers, and a bug becomes a ticket in the same tracker.
- `implement-spec` - parallel implementer subagents on an integration branch. One agent on one ticket is cheaper to run and far cheaper to debug.
- `improve-codebase-architecture` - a periodic survey that writes an HTML report. The review axis plus `codebase-design` covers a solo repo; run the deepening questions directly when a module feels wrong.
- `wayfinder` - decision maps for an effort too big to see. Kept as an escape hatch, not a skill: when a project is genuinely foggy, write `.scratch/<effort>/map.md` with a destination, decisions so far, and a not-yet-specified section, and work it one decision at a time.

**Covered by something smaller.**

- `pr` - the template is the useful part, so it is `templates/PR.md`, not a skill.
- `prototype` - folded into the `spike` row of the scope switch, keeping its two rules: the question is written before the code, and the code never merges.
- `git-guardrails-claude-code` - a Claude Code hook that blocks dangerous git. Replaced by a harness-neutral pre-commit hook that runs the project's own checks (`scripts/hooks/pre-commit`), which catches the mistake the dangerous command would have made.
- `handoff`, `claude-handoff` - a portable summary of a session. The ticket is the handoff, and it is already a file.
- `wait-what` - one sentence of habit ("re-pitch it in plain English, using the glossary"). Not a process.
- `wizard` - an interactive bash script for steps only a human can take. One human, a handful of secrets: `.env.example` plus a checklist in the ticket is less machinery than a generated wizard.

**Stack-specific or a different job.**

- `migrate-to-shoehorn` - a TypeScript test-assertion migration.
- `setup-ts-deep-modules` - dependency-cruiser wiring, TypeScript only.
- `scaffold-exercises` - course authoring.
- `teach`, `loop-me`, `ea` - learning workspaces, workflow design, executive assistance.
- `perfect-docs` - the target state of a library docs site.
- `software-factory` - vocabulary for a factory of agents.
- `writing-beats`, `writing-fragments`, `writing-shape` - article writing.
- `to-questionnaire` - a questionnaire for a third party who holds knowledge you need. No third party.

## Adapted

Every adaptation is marked in the skill file itself, at the top of the body, with one line starting `Adapted from`. The rule followed: change the mechanism, keep the discipline.

| Skill | What changed | Why |
|---|---|---|
| `grilling` | "Dispatch a sub-agent to find the fact" became "look it up yourself, or hand it to a subagent if your harness has one" | Subagent dispatch is a harness feature, not a discipline |
| `research` | The background agent is optional; the primary-source rule is not | Same reason |
| `to-spec` | Publishes to `.scratch/<feature>/spec.md` instead of an issue tracker; triage label removed; one line added: what would make this design wrong | No tracker service, no labels, and a spec that cannot be wrong is a wish |
| `to-tickets` | Local markdown only; tracker branches and triage labels removed; a `spike` ticket type added; the expand/migrate/contract rule for wide refactors kept | One tracker shape, and spikes need a home that is not a prototype skill |
| `implement` | Fetches the ticket from `.scratch/`; commits only when G5 passes; review findings recorded on the ticket | The gate is the commit condition |
| `code-review` | Two subagents run in parallel where the harness supports it, sequentially where it does not; standards sources are this repo's files | Same discipline, no assumption about subagents |
| `retro` | Points at this repo's files and at `WORKFLOW.md` | Paths changed |
| all twelve | `disable-model-invocation` frontmatter and `agents/openai.yaml` UI metadata removed | The skills here are documents reached by path from `WORKFLOW.md`, so invocation is decided there, and it works in any harness |

## The Antigravity layer

Antigravity is the harness this workflow runs in by default, so it gets a first-class path instead of the generic one. Three decisions, all about where a file goes and how much of it loads on every turn.

**A rule, not a longer `AGENTS.md`.** Antigravity keeps a standalone `AGENTS.md` always on, so the pointer already worked there. What it could not do is carry the loop: `AGENTS.md` is shared with Codex and every other harness, and pasting the loop into it would inject 8.7 KB into every turn of every harness. The loop payload goes in `.agents/rules/workflow.md` with `trigger: always_on`, a file only Antigravity reads.

**The rule is a projection, not a copy.** `always_on` means the whole file is in the prompt on every turn, inside a 20,000-token budget shared with every other always-on rule, and any file over 24 KB is truncated. `WORKFLOW.md` is 8.7 KB, and most of it is stage detail that matters only while you are in that stage. The rule keeps what changes behaviour on any turn: the stage table, one line per gate, the six standing rules, the scope switch, and the mechanical gate command. Everything else is read from `.workflow/docs/loop.md` and `.workflow/WORKFLOW.md` when the stage arrives, which the rule tells the agent to do first. That is 4.1 KB against 8.7 KB, and the part left out is the part no turn needs. The README already summarises the loop the same way, so this is not a new kind of copy; the rule says in its first paragraph that `WORKFLOW.md` wins, so drift is resolvable in one read.

**One file at the top of `.agents/rules/`.** Antigravity scans that folder one level deep. A tidier layout, one rule per stage, would be ignored with no message.

Two details the format forces. The frontmatter key is `trigger`, and a missing or unrecognised value is discarded without a warning, so `alwaysOn` in camelCase is not a weak rule but no rule at all. `description` is required for `model_decision` and is the fallback text when an always-on rule is demoted for budget, so it is written for that case.

Skills are linked into `.agents/skills/`, which is where Antigravity looks and where the Codex adapter already put them, so nothing moved and nothing is duplicated. One level deep, as its scan requires. Antigravity's docs do not say whether it follows a symlinked skill folder; if `/skills` comes up empty, that is the assumption to test first, and `adapters/antigravity.md` carries the fallback.
