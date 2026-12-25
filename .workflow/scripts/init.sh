#!/usr/bin/env bash
# Install the engineering workflow into a project.
#
#   ./scripts/init.sh ~/code/my-project          copy the workflow into .workflow/
#   ./scripts/init.sh --link ~/code/my-project   symlink .workflow/ to this checkout
#   ./scripts/init.sh --hooks ~/code/my-project  also point git at the pre-commit hook
#   ./scripts/init.sh --antigravity ~/code/proj  also write the Antigravity layer
#
# The Antigravity layer is .agents/rules/workflow.md, an always_on rule carrying the
# loop. It is written when you pass --antigravity, or on its own when ~/.gemini exists
# on this machine. --no-antigravity skips it either way.
#
set -euo pipefail

MODE=copy
FORCE=0
HOOKS=0
ANTIGRAVITY=auto
AG_WHY=""
TARGET=""

usage() {
  awk 'NR==1 { next } /^#/ { sub(/^# ?/, ""); print; next } { exit }' "$0"
}

while [ $# -gt 0 ]; do
  case "$1" in
    --link) MODE=link; shift ;;
    --force) FORCE=1; shift ;;
    --hooks) HOOKS=1; shift ;;
    --antigravity) ANTIGRAVITY=yes; AG_WHY="--antigravity"; shift ;;
    --no-antigravity) ANTIGRAVITY=no; shift ;;
    -h|--help) usage; exit 0 ;;
    -*) echo "unknown option: $1" >&2; usage; exit 2 ;;
    *) TARGET="$1"; shift ;;
  esac
done

[ -n "$TARGET" ] || { usage; exit 2; }

# Antigravity is the only layer that needs deciding: the App, the CLI and the IDE all
# read ~/.gemini, so its presence is the signal that this machine runs it.
if [ "$ANTIGRAVITY" = auto ]; then
  if [ -n "${HOME:-}" ] && [ -d "$HOME/.gemini" ]; then
    ANTIGRAVITY=yes
    AG_WHY="found $HOME/.gemini"
  else
    ANTIGRAVITY=no
  fi
fi

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
mkdir -p "$TARGET"
TARGET="$(cd "$TARGET" && pwd)"
WF="$TARGET/.workflow"

if [ -e "$WF" ] && [ "$FORCE" -ne 1 ]; then
  echo "error: $WF already exists. Re-run with --force to replace it." >&2
  exit 1
fi
rm -rf "$WF"

if [ "$MODE" = link ]; then
  ln -s "$SRC" "$WF"
  echo "linked  .workflow -> $SRC"
else
  mkdir -p "$WF"
  ( cd "$SRC" && tar -cf - --exclude ./.git . ) | ( cd "$WF" && tar -xf - )
  echo "copied  workflow into .workflow/"
fi

# Pin the version, so a project records which workflow it was built with.
REV="unknown"
if git -C "$SRC" rev-parse --short HEAD >/dev/null 2>&1; then
  REV="$(git -C "$SRC" rev-parse --short HEAD)"
elif [ -f "$SRC/VERSION" ]; then
  REV="$(cut -d' ' -f1 "$SRC/VERSION")"
fi
if [ "$MODE" = copy ]; then
  printf '%s %s\n' "$REV" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$WF/VERSION"
fi

# AGENTS.md: the pointer most harnesses read.
AGENTS="$TARGET/AGENTS.md"
BLOCK='<!-- workflow:start -->
## Workflow

This repository uses `.workflow/WORKFLOW.md`. Read it before starting any work, and follow
the stage and gate it names. Skills are plain documents under `.workflow/skills/<name>/SKILL.md`;
read one when a stage or gate points at it. Artifacts live at the paths `WORKFLOW.md` names.
<!-- workflow:end -->'

if [ -f "$AGENTS" ] && grep -q 'workflow:start' "$AGENTS"; then
  awk -v block="$BLOCK" '
    /<!-- workflow:start -->/ { print block; skip=1; next }
    /<!-- workflow:end -->/ { skip=0; next }
    !skip { print }
  ' "$AGENTS" > "$AGENTS.tmp" && mv "$AGENTS.tmp" "$AGENTS"
  echo "updated AGENTS.md"
elif [ -f "$AGENTS" ]; then
  printf '\n%s\n' "$BLOCK" >> "$AGENTS"
  echo "appended  AGENTS.md"
else
  printf '# %s\n\n%s\n' "$(basename "$TARGET")" "$BLOCK" > "$AGENTS"
  echo "wrote     AGENTS.md"
fi

# CLAUDE.md: Claude Code inlines imports, so the loop is in context from message one.
CLAUDE="$TARGET/CLAUDE.md"
if [ -f "$CLAUDE" ]; then
  if ! grep -qF '@.workflow/WORKFLOW.md' "$CLAUDE"; then
    printf '\n@.workflow/WORKFLOW.md\n' >> "$CLAUDE"
    echo "appended  CLAUDE.md"
  fi
else
  printf '# %s\n\n@.workflow/WORKFLOW.md\n' "$(basename "$TARGET")" > "$CLAUDE"
  echo "wrote     CLAUDE.md"
fi

# Skills where the harnesses look for them.
for dir in "$WF"/skills/*/; do
  name="$(basename "$dir")"
  for base in .claude/skills .agents/skills; do
    mkdir -p "$TARGET/$base"
    link="$TARGET/$base/$name"
    if [ -e "$link" ] && [ ! -L "$link" ]; then
      echo "kept      $base/$name (already there)"
      continue
    fi
    ln -sfn "../../.workflow/skills/$name" "$link"
  done
done
echo "linked    skills into .claude/skills and .agents/skills"

# Antigravity: one always-on rule carrying the loop. It scans .agents/rules/ one level
# deep and silently drops a rule whose frontmatter has no valid `trigger`, so the file
# is a direct child and its frontmatter comes from templates/antigravity-rules.md.
if [ "$ANTIGRAVITY" = yes ]; then
  mkdir -p "$TARGET/.agents/rules"
  RULE="$TARGET/.agents/rules/workflow.md"
  if [ -f "$RULE" ] && ! grep -q 'workflow:antigravity' "$RULE"; then
    echo "kept      .agents/rules/workflow.md (already there, not ours)"
  else
    cp "$WF/templates/antigravity-rules.md" "$RULE"
    echo "wrote     .agents/rules/workflow.md (always_on rule)"
  fi
fi

mkdir -p "$TARGET/.scratch" "$TARGET/docs/adr" "$TARGET/docs/research"

if [ ! -f "$TARGET/PROJECT.md" ]; then
  cp "$WF/templates/PROJECT.md" "$TARGET/PROJECT.md"
  echo "wrote     PROJECT.md (from the template, to fill at stage 0)"
fi

if [ ! -f "$TARGET/checks.sh" ]; then
  cat > "$TARGET/checks.sh" <<'CHECKS'
#!/usr/bin/env bash
# One command that proves this project is green. Gate G5 runs it before every commit.
# Replace the placeholder with your real check: typecheck, then the test suite.
set -euo pipefail
echo "checks.sh: no checks defined yet. Edit this file."
# pnpm typecheck && pnpm test
CHECKS
  chmod +x "$TARGET/checks.sh"
  echo "wrote     checks.sh (to fill in)"
fi

if [ "$HOOKS" -eq 1 ]; then
  if git -C "$TARGET" rev-parse --git-dir >/dev/null 2>&1; then
    git -C "$TARGET" config core.hooksPath .workflow/scripts/hooks
    chmod +x "$WF/scripts/hooks/pre-commit" 2>/dev/null || true
    echo "hooks     git will run .workflow/scripts/hooks/pre-commit"
  else
    echo "hooks     skipped: $TARGET is not a git repository"
  fi
else
  echo "hooks     not installed. To install: (cd $TARGET && git config core.hooksPath .workflow/scripts/hooks)"
fi

cat <<NEXT

Next:
  1. cd $TARGET
  2. Open it with your agent and say: read .workflow/WORKFLOW.md, start at stage 0
  3. Fill PROJECT.md, then run gate-check.sh to see what is still missing

Workflow version: $REV
NEXT

if [ "$ANTIGRAVITY" = yes ]; then
  printf '\nAntigravity: /skills should list the twelve, and the Rules list should show\n.agents/rules/workflow.md (%s).\n' "$AG_WHY"
fi
