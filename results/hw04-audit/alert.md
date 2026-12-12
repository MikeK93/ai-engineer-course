# P7.28 key-budget alert

Human report after a tiny daily cap. Response body:

```json
{"error":"daily key budget exceeded","spent_usd":0.00055335,"cap_usd":0.0001}
```

`alerts.jsonl` line:

```json
{"alert": "key_budget_warning", "trace_id": "abcc1ea6e3144fdc8f26e6b51c2f7e00", "spent_usd": 0.00055335, "cap_usd": 0.0001}
```

One alert, named `key_budget_warning`, with the trace id, spend, and cap. README `# Production` → Key budget alert says who acts and what to do.

Restore after this drill: set `API_KEY_BUDGET_USD` back to `10` and restart the API. This note does not record that restore.
