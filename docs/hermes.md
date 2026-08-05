# Hermes integration

Hermes is the scheduler; the spend tracker remains the source of truth. The computer and Hermes gateway must be running at the scheduled time.

## Deterministic weekly job

```bash
mkdir -p ~/.hermes/scripts ~/.hermes/skills
cp scripts/hermes-weekly-spend-sync.sh ~/.hermes/scripts/
PROJECT_DIR="$(pwd)"
hermes cron create '0 21 * * 0' \
  --name 'Weekly private spend update' \
  --script hermes-weekly-spend-sync.sh \
  --no-agent \
  --deliver local \
  --workdir "$PROJECT_DIR"
```

This runs Sundays at 21:00 local time. It imports only unseen UPI alerts and unseen credit-card statements, rebuilds rolling-seven-day, month-to-date, and YTD dashboards, writes status-only job output, and shows a generic macOS notification.

```bash
hermes cron status
hermes cron list --all
```

## Optional Hermes LLM insights

```bash
cp -R hermes-skill/private-spend-insights ~/.hermes/skills/
hermes config get model
```

The skill may read only `.private-spend-auditor/hermes-insight-context.json`. It excludes PDFs, email bodies, identifiers, UPI references, and individual transaction rows. It includes aggregate totals, counts, categories, card/bank groupings, trends, and top-merchant aggregate labels.

If the configured provider is hosted, those aggregates leave the machine. Enable agent mode only after explicitly accepting that disclosure. Keep `--no-agent` for a fully local scheduler, or configure Hermes with a loopback-only local model first.

When approved, attach `private-spend-insights` to the cron job and switch it to agent mode. The skill validates its JSON before embedding insights in dashboards and maintains bounded aggregate-only memory. It cannot rewrite parsers, application code, schedules, privacy rules, or itself.
