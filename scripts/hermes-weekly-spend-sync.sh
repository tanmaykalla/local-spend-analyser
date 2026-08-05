#!/bin/bash
set -u

project_dir="${SPEND_TRACKER_PROJECT:-$PWD}"
if [ ! -x "$project_dir/.venv/bin/spend-tracker" ]; then
  echo 'Weekly spend update: failed | set SPEND_TRACKER_PROJECT or configure the Hermes workdir'
  exit 1
fi
cd "$project_dir" || {
  echo 'Weekly spend update: failed | project directory unavailable'
  exit 1
}

result=$(PYTHONWARNINGS=ignore .venv/bin/spend-tracker scheduled-sync \
  --max-messages 100 \
  --months 8 \
  --days 7 2>/dev/null)
exit_code=$?

if [ "$exit_code" -eq 0 ]; then
  echo "$result"
  echo 'Aggregate insight context: .private-spend-auditor/hermes-insight-context.json'
  osascript -e 'display notification "Weekly spend dashboards are refreshed." with title "Private Spend Auditor"' >/dev/null 2>&1 || true
else
  echo 'Weekly spend update: failed | run spend-tracker jobs locally for status'
fi

exit "$exit_code"
