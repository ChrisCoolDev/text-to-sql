# Antigravity

`scripts/init.sh` does all of this. It writes the Antigravity layer when you pass `--antigravity`, or on its own when `~/.gemini` exists on the machine; `--no-antigravity` turns it off.

## What it writes

- `.agents/rules/workflow.md`, with frontmatter that makes it an always-on rule:

  ```markdown
  ---
  trigger: always_on
  description: "The engineering loop this repository runs on: ..."
  ---
  ```

  Antigravity injects an `always_on` rule in full on every turn, so the rule carries only what a turn needs: the stage table, one line per gate, the six standing rules, the scope switch, and a pointer to `.workflow/docs/loop.md` for the stage in hand. The full checklists and the failure procedure stay in `.workflow/WORKFLOW.md`, which the rule names as the authority. The payload is `templates/antigravity-rules.md` in this repository.

- `.agents/skills/<name>` symlinks to `.workflow/skills/<name>`, one level deep, which is as deep as Antigravity's scan reaches. Each `SKILL.md` carries the `name` and `description` it reads to decide when a skill applies, and `/<skill-name>` invokes one directly.

- The `AGENTS.md` block stays as it is. Antigravity keeps a standalone `AGENTS.md` always on as well, so that file holds the pointer and the rule holds the loop; neither repeats the other.

## Check it works

In the Antigravity CLI, `/skills` lists the twelve skills under the workspace. In the App: Settings, Projects, the project, Customizations, then the Rules and Skills lists.

Ask the agent: *"Which stage are we in, and what does G3 require before I can move on?"* The answer comes from the rule, with no file read. If the agent goes looking for `WORKFLOW.md` instead, the rule is not loading, and the frontmatter is the first suspect: Antigravity discards a rule whose `trigger` is missing or is not one of `always_on`, `glob`, `model_decision`, `manual`.

## Notes

- The key is `trigger`. A file with `alwaysOn`, or with the mode under another name, is not a weaker rule: it is silently discarded, and nothing reports it.
- Antigravity scans `.agents/rules/` one level deep. A rule at `.agents/rules/security/keys.md` is ignored unless `.agents/rules.json` names it, so this layer is a single file at the top.
- A rule file over 24 KB is truncated, and every always-on rule shares a 20,000-token budget, after which Antigravity demotes the largest files to pointers. That budget is why the rule is a summary and not a copy of `WORKFLOW.md`.
- Rules and skills are reread before every turn, so an edit applies to the next message. In the CLI, `/skills reload` refreshes the slash commands after a skill is added or removed.
- In Restricted Mode, rules and skills load without trusting the folder; hooks and MCP servers do not. The loop survives the mode; the pre-commit hook does not.
- Antigravity ships built-ins that overlap the loop: `/grill-me` for one design question at a time (stage 1), `/plan` for a written plan before edits (stages 3 and 4), `/learn` to turn a correction into a rule or a skill (stage 8), `/rewind` to drop a turn that is drifting. They write into Antigravity's own format. The artifacts the gates check are still the ones `WORKFLOW.md` names.
- Antigravity's docs do not say whether it follows a symlinked skill folder. If `/skills` comes up empty, that is the assumption to test first, and copies are the fallback: `cp -R .workflow/skills/. .agents/skills/`.
- Do not paste the loop into `AGENTS.md` as well. One home per rule, and the rule file is the one Antigravity keeps in context without a read.
