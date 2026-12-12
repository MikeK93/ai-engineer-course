# P7.22 trace

Human report from `trace --last` style output. Trace id not recorded.

```
stop    max_seconds
tokens  in=3573 out=36
cost    0.00055755
flags   -
stage            ms
guardrails guardrails  0
model llm  1389
tool search_corpus  -
model llm  1985
tool search_corpus  -
```

`search_corpus` prints `-` because `StepRecord.ms` is empty on a tool step. The tool duration sits on `ToolCallRecord` (`ms`, and `search_ms` / `rerank_ms` for corpus search). This screen does not show those fields.

Guardrails is 0 ms. The two model stages are 1389 ms and 1985 ms, about 3.4 s together. The stage to attack first is the model.
