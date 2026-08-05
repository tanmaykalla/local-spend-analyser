# Insight output schemas

## Dashboard insight candidate

Write valid JSON with all nine view objects:

```json
{
  "generated_at": "ISO-8601 timestamp",
  "views": {
    "cc": {
      "week": {"summary": "...", "findings": [], "actions": []},
      "month": {"summary": "...", "findings": [], "actions": []},
      "ytd": {"summary": "...", "findings": [], "actions": []}
    },
    "upi": {
      "week": {"summary": "...", "findings": [], "actions": []},
      "month": {"summary": "...", "findings": [], "actions": []},
      "ytd": {"summary": "...", "findings": [], "actions": []}
    },
    "combined": {
      "week": {"summary": "...", "findings": [], "actions": []},
      "month": {"summary": "...", "findings": [], "actions": []},
      "ytd": {"summary": "...", "findings": [], "actions": []}
    }
  }
}
```

Each finding is:

```json
{"title": "Short title", "evidence": "Exact aggregate evidence"}
```

Each action is:

```json
{"action": "Specific action", "reason": "Evidence-linked reason"}
```

Use no more than three findings and three actions per view. Use empty arrays when the data does not support an insight.

## Insight memory

```json
{
  "version": 1,
  "updated_at": "ISO-8601 timestamp",
  "recurring_patterns": [
    {
      "scope": "cc|upi|combined",
      "observation": "Aggregate-only observation",
      "first_seen": "YYYY-MM-DD",
      "last_seen": "YYYY-MM-DD",
      "supporting_runs": 2,
      "status": "active|superseded"
    }
  ],
  "run_summaries": [
    {
      "date": "YYYY-MM-DD",
      "signals": ["Short aggregate-only signal"]
    }
  ]
}
```

Write the memory atomically through a temporary file and set mode `0600`.
