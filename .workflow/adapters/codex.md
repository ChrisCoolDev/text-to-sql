# Codex

`scripts/init.sh` does all of this.

## What it writes

- `AGENTS.md` at the project root, with a block pointing at the workflow:

  ```markdown
  ## Workflow

  This repository uses `.workflow/WORKFLOW.md`. Read it before starting any work,
  and follow the stage and gate it names. Skills are plain documents under
  `.workflow/skills/<name>/SKILL.md`; read one when a stage or gate points at it.
  ```

  Codex reads `AGENTS.md` automatically. Existing content in the file is kept; the block is appended once, between markers.

- `.agents/skills/<name>` symlinks, for harnesses that read a skills directory.

## Check it works

Start a session and ask: *"Read .workflow/WORKFLOW.md and tell me which stage we are in."* It should answer with the stage table and ask for `PROJECT.md`.

## Notes

- Codex forks context for subagents by default in some versions. `skills/code-review` and `skills/research` both say to start a subagent with a fresh window; if the harness cannot, they say what to do instead.
