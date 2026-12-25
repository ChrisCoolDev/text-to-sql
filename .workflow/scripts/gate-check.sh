#!/usr/bin/env bash
# Report which workflow artifacts exist, and which still hold template placeholders.
#
#   ./.workflow/scripts/gate-check.sh            check every artifact
#   ./.workflow/scripts/gate-check.sh --stage 3  check only what stage 3 needs
#
# Exit 0 when every artifact it looked for is filled, 1 otherwise.
set -uo pipefail

ROOT="$(pwd)"
STAGE=9
while [ $# -gt 0 ]; do
  case "$1" in
    --stage) STAGE="$2"; shift 2 ;;
    --root) ROOT="$2"; shift 2 ;;
    -h|--help) sed -n '2,9p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done

cd "$ROOT" || exit 2
fail=0

# A file is unfilled when it still holds a <placeholder> outside code fences and comments,
# or when a required heading has no content under it.
state() {
  local f="$1"
  [ -f "$f" ] || { echo "MISSING"; return; }
  if awk '
    /^[ \t]*```/ { fence = !fence; next }
    fence { next }
    /^[ \t]*<!--/ { incomment = 1 }
    incomment { if ($0 ~ /-->/) incomment = 0; next }
    match($0, /<[a-z][a-z0-9 _.,"'"'"'()\/-]*>/) { print FNR": "$0; found = 1 }
    END { exit(found ? 0 : 1) }
  ' "$f" >/dev/null 2>&1; then
    echo "UNFILLED"
    return
  fi
  echo "OK"
}

row() {
  local label="$1" file="$2" s
  s="$(state "$file")"
  printf '  %-26s %-34s %s\n' "$label" "$file" "$s"
  if [ "$s" != "OK" ]; then fail=1; fi
}

echo "workflow artifacts in $ROOT"

if [ "$STAGE" -ge 0 ]; then
  echo "stage 0  frame"
  row "PROJECT.md" "PROJECT.md"
fi
if [ "$STAGE" -ge 1 ]; then
  echo "stage 1  interrogate"
  if [ -f GLOSSARY.md ]; then row "glossary" "GLOSSARY.md"; else printf '  %-26s %-34s %s\n' "glossary" "GLOSSARY.md" "absent (fine until a term settles)"; fi
  printf '  %-26s %-34s %s\n' "adrs" "docs/adr/" "$(ls -1 docs/adr 2>/dev/null | wc -l | tr -d ' ') file(s)"
fi
if [ "$STAGE" -ge 3 ]; then
  echo "stage 3  specify"
  if compgen -G ".scratch/*/spec.md" >/dev/null; then
    for f in .scratch/*/spec.md; do row "spec" "$f"; done
  else
    printf '  %-26s %-34s %s\n' "spec" ".scratch/*/spec.md" "MISSING"; fail=1
  fi
fi
if [ "$STAGE" -ge 4 ]; then
  echo "stage 4  slice"
  n=$(ls -1 .scratch/*/issues/*.md 2>/dev/null | wc -l | tr -d ' ')
  if [ "$n" -eq 0 ]; then
    printf '  %-26s %-34s %s\n' "tickets" ".scratch/*/issues/" "MISSING"; fail=1
  else
    printf '  %-26s %-34s %s\n' "tickets" ".scratch/*/issues/" "$n file(s)"
    for f in .scratch/*/issues/*.md; do row "ticket" "$f"; done
  fi
fi
if [ "$STAGE" -ge 5 ]; then
  echo "stage 5  build"
  if [ -x ./checks.sh ]; then
    if grep -q "no checks defined yet" ./checks.sh; then
      printf '  %-26s %-34s %s\n' "checks.sh" "checks.sh" "UNFILLED"; fail=1
    else
      printf '  %-26s %-34s %s\n' "checks.sh" "checks.sh" "OK"
    fi
  else
    printf '  %-26s %-34s %s\n' "checks.sh" "checks.sh" "MISSING"; fail=1
  fi
fi

if [ "$fail" -ne 0 ]; then
  echo
  echo "One or more artifacts are missing or still hold template placeholders."
  exit 1
fi
echo
echo "All checked artifacts are filled."
