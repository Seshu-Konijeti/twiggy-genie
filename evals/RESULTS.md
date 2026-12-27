# Eval results

| metric | value |
|---|---|
| intents_run | 1 |
| llm_infra_errors_excluded | 0 |
| intents_scored | 1 |
| task_success | 0/1 (0%) |
| constraint_violations | 0 |
| intents_with_violation | 0 |
| avg_tool_calls | 0 |
| avg_latency_s | 0.0 |
| p95_latency_s | 0.0 |
| tokens_in | 0 |
| tokens_out | 0 |
| est_cost_usd | 0.0 |
| cost_note | assumed USD 0.3 in / 2.5 out per 1M tokens; actual cost is 0 on a free tier |
| unchecked_expectation_keys | [] |

## Failures

| id | request | problem |
|---|---|---|
| 1 | order something spicy under 300 that arrives in 30 minutes, no peanuts | chat HTTP 500: Internal Server Error |
