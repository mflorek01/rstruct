# Common agent interface

The external agent command receives one JSON object on standard input:

```json
{
  "task": {"id": "deep-current-01", "question": "..."},
  "condition": "A",
  "condition_root": ".../conditions/A",
  "tools": ["search", "read", "history"],
  "limits": {"retrieved_bytes": 120000, "tool_calls": 20},
  "output_schema": "rstruct-benchmark-answer/v1"
}
```

It must write exactly one JSON object:

```json
{
  "schema": "rstruct-benchmark-answer/v1",
  "answer": "concise prose answer",
  "source_anchors": ["maxcut:note:...#finding"],
  "claims": [
    {"text": "one substantive statement", "source_anchors": ["..."]}
  ],
  "proposed_experiments": [],
  "confidence": "low|medium|high"
}
```

All conditions use the same output schema and anchor-based scorer. The harness,
not the agent, records tool calls, bytes, elapsed time, and process-level input
and output sizes. A fresh process is used for every task and repetition.

