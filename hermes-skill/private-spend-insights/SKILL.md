---
name: private-spend-insights
description: Refresh and analyze the local Private Spend Auditor dashboards after a scheduled credit-card and UPI sync. Use for weekly, month-to-date, and year-to-date spend analysis, evidence-backed trend detection, recurring-pattern memory, and actionable insights derived only from the tracker’s aggregate insight context.
---

# Private Spend Insights

Generate grounded narrative insights for the local credit-card, UPI, and combined dashboards. Treat all financial data as sensitive.

## Weekly workflow

1. Check the scheduler script result injected into the task. If sync failed, do not analyze stale data. Return a short failure status and stop.
2. Read only `.private-spend-auditor/hermes-insight-context.json` and, if present, `.private-spend-auditor/insight-memory.json`.
3. Never read the encrypted database, statement PDFs, Gmail/email bodies, parser fixtures, dashboard HTML, OAuth material, Keychain data, or files containing individual transaction rows.
4. Read [references/insight-schema.md](references/insight-schema.md) before producing output.
5. Compare the current week, month-to-date, and YTD aggregates. Distinguish an incomplete current period from a completed historical period.
6. Write `.private-spend-auditor/hermes-insights.candidate.json` using the required schema.
7. Run:

   ```bash
   PYTHONWARNINGS=ignore .venv/bin/spend-tracker apply-hermes-insights \
     .private-spend-auditor/hermes-insights.candidate.json
   ```

8. Update `.private-spend-auditor/insight-memory.json` using the bounded learning rules below. Keep permissions owner-only.
9. Return a concise status with new CC statement count, new UPI spend count, and refreshed periods. Do not include amounts, merchants, account/card aliases, or analysis text in the final status. The deterministic wrapper owns the generic local notification.

## Analysis rules

- Use only values present in the aggregate context. Never estimate missing values.
- State evidence with exact aggregate amounts, transaction counts, percentages, categories, or merchant totals.
- Do not infer intent, necessity, waste, affordability, or fraud from a merchant/category alone.
- Treat week as rolling seven days, month as month-to-date, and YTD as January 1 through today.
- Avoid annualizing partial periods.
- Recommend switching cards only when the context supplies verified card-policy evidence.
- Flag concentration, acceleration, repeated fees, or category shifts; do not manufacture causal explanations.
- Keep summaries compact and provide at most three findings and three actions per view.
- Prefer insights that change a decision over merely restating totals.

## Bounded learning

Use `insight-memory.json` to improve comparisons across runs, not to rewrite this skill, application code, parsers, schedules, or privacy rules.

- Store aggregate baselines, recurring patterns, prior recommendations, and whether later aggregates supported them.
- Promote a pattern to `recurring_patterns` only after evidence in at least two different scheduled runs.
- Mark superseded observations instead of silently rewriting history.
- Keep at most 20 recurring patterns and 12 run summaries.
- Never store individual transactions, raw merchant strings beyond already-aggregated top-merchant labels, account identifiers, email content, or source documents.
- Do not learn or persist a card-benefit claim unless it came from verified policy data in the context.
