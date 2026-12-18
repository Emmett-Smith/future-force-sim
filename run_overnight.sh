#!/usr/bin/env bash
# Keeps Claude Code working on PROMPT.md for ~10 hours, resuming after each session ends.
# Run INSIDE a container / devcontainer / VM, because permissions are skipped.
set -u
cd "$(dirname "$0")"

HOURS=${HOURS:-10}
END=$(( $(date +%s) + HOURS*3600 ))
mkdir -p logs
git init -q 2>/dev/null || true

FIRST=1
while [ "$(date +%s)" -lt "$END" ]; do
  TS=$(date +%Y%m%d-%H%M%S)
  if [ $FIRST -eq 1 ]; then
    MSG="Read PROMPT.md in full and execute it. You are the Orchestrator. Work autonomously; never wait for input."
    claude -p "$MSG" --dangerously-skip-permissions > "logs/session-$TS.log" 2>&1
    FIRST=0
  else
    MSG="Resume the overnight build. Re-read PROMPT.md, PROGRESS.md and DECISIONS.md, then continue from the next unfinished item. Never wait for input."
    claude -p "$MSG" --continue --dangerously-skip-permissions > "logs/session-$TS.log" 2>&1
  fi
  echo "[$TS] session ended with code $?" >> logs/runner.log
  # Back off a bit (helps if a usage limit was hit)
  sleep 120
done
echo "Overnight run finished at $(date)" >> logs/runner.log
