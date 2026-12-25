# Engineering workflow

One file you hand your agent at the start of a project, and the gates that stop it drifting.

Agents do not fail because they cannot write code. They fail because nothing in the process asks them to state the problem, look before theorising, or prove a claim before making it. A longer prompt does not fix that. A small number of stages, each with an artifact you can read and a gate you can check, does.

## Install

```bash
git clone https://github.com/ChrisCoolDev/engineering-workflow.git ~/engineering-workflow
~/engineering-workflow/scripts/init.sh ~/code/my-project
```

Then open the project with your agent and say:

> Read `.workflow/WORKFLOW.md`. Start at stage 0.

`init.sh` vendors the workflow into the project at `.workflow/`, writes the pointer file your harness reads (`AGENTS.md` for Codex and most agents, `CLAUDE.md` for Claude Code), links the skills where those harnesses look for them, and creates `.scratch/` and `docs/adr/`.

Antigravity gets one more file. The skills also land in `.agents/skills/`, which is where it looks for them, so `/<skill-name>` works. And `init.sh` writes `.agents/rules/workflow.md`, an `always_on` rule carrying the loop itself, because Antigravity injects an always-on rule on every turn and that is the only way the gates are in front of the agent before it starts. That layer is written when you pass `--antigravity`, or on its own when `~/.gemini` exists on the machine; `--no-antigravity` turns it off. `adapters/antigravity.md` explains the file and how to check it loaded.

Each project gets its own pinned copy, so editing the workflow later never changes a project you have already shipped. To pull a workflow change into a project, re-run `init.sh --force` on it: `.workflow/` is replaced, and nothing else in the project is touched. Use `--link` instead if you want the project to follow this checkout live while you are still shaping the loop.

## The loop

| # | Stage | Artifact | Gate |
|---|---|---|---|
| 0 | Frame | `PROJECT.md` | The problem statement contains no solution, the done-condition is observable by a stranger, at least one non-goal is named |
| 1 | Interrogate | `GLOSSARY.md`, `docs/adr/` | The design tree's frontier is empty, every fact was looked up rather than asked, every decision carries its reason and what would reverse it |
| 2 | Ground | `docs/research/<slug>.md` | Every load-bearing claim cites a primary source, or is marked unverified |
| 3 | Specify | `.scratch/<feature>/spec.md` | Acceptance criteria are observable, seams are confirmed before any test, out-of-scope is not empty |
| 4 | Slice | `.scratch/<feature>/issues/NN-*.md` | Ticket 1 is a tracer bullet, every ticket is vertical and demoable, every ticket fits one session |
| 5 | Build | commits and tests | A test went red first, the suite is green, every criterion is checked off with output |
| 6 | Review | review report | Both axes ran, every finding is fixed or recorded with a reason |
| 7 | Ship | commit or PR body | Before/after evidence is output, the door call is made |
| 8 | Retro | environment changes | Each item became a check or was dropped with a reason |

Stage 2 is conditional: skip it when nothing in the spec rests on an external fact you do not already know. Stages 0 to 4 run once per project or feature. Stages 5 to 8 repeat per ticket.

## What is in here

```
WORKFLOW.md         the file you hand the agent
docs/loop.md        each stage in depth: why it exists, how it fails
docs/decisions.md   what was kept, dropped and adapted from the source skills
docs/example.md     the loop run against a real project
skills/             twelve skills, MIT, adapted for one engineer and one agent
templates/          one file per artifact, placeholders spelled out
                    antigravity-rules.md is the always-on rule init.sh installs
adapters/           Claude Code, Codex, Antigravity, and a plain prompt for anything else
scripts/            init.sh, gate-check.sh, hooks/pre-commit
CREDITS.md          attribution, file by file
LICENSE, LICENSES/  MIT, with the upstream notice kept
```

## Where it comes from

The skills are Matt Pocock's, from [mattpocock/skills](https://github.com/mattpocock/skills) at commit `688f28b1`, MIT licensed. Kept verbatim where they were already right, adapted where they assumed a team. `docs/decisions.md` records every change and every rejection, and `CREDITS.md` carries the attribution.

## What is not in here, and why

- **Triage.** It turns strangers' bug reports into agent-ready work. You have no strangers. A bug becomes a ticket in the same tracker.
- **A hosted issue tracker.** Solo work needs files, not a service. Tickets are markdown under `.scratch/`.
- **Parallel implementer subagents.** They pay off across a team's ticket graph. One agent on one ticket is faster to debug and cheaper to run.
- **Teaching, writing and assistant skills.** Not engineering workflow.

## Change it

This repository is yours. Keep one home per rule: if a gate changes, it changes in `WORKFLOW.md` and nowhere else. If a skill changes, change the file and add a line to `docs/decisions.md`.
