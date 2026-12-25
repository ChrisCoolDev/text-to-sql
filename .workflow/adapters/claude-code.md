# Claude Code

`scripts/init.sh` does all of this. This page explains what it wrote and how to check it.

## What it writes

- `CLAUDE.md` at the project root, containing one import line:

  ```markdown
  @.workflow/WORKFLOW.md
  ```

  Claude Code inlines imported files, so the loop is in context from the first message, with no instruction to read anything.

- `.claude/skills/<name>` as a relative symlink to `.workflow/skills/<name>`, for each of the twelve skills. Claude Code loads them by their frontmatter description, so the agent can also reach one on its own.

## Check it works

Open the project and ask: *"Which stages does the workflow define, and what is gate G3?"* The answer comes from `WORKFLOW.md`. If it does not, the import failed: check that `CLAUDE.md` exists at the root and that `.workflow/WORKFLOW.md` is there.

## Notes

- The skills are plain documents. If the symlinks break (a move, a zip that dropped them), nothing is lost: `WORKFLOW.md` tells the agent to read `skills/<name>/SKILL.md` by path.
- Do not add a second copy of the loop to `CLAUDE.md`. One home per rule, or the two drift.
