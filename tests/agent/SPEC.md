# Agent test spec harvested from the lesson checks

Source: lecturer `starter/check.py` for lessons 11, 12, and 13. Names below are the assertions to port into `tests/agent/`. Shop fixtures (`search_products`, `get_order`, bike model `V2`) are not ported; the assertion is.

Live checks are outside this list: lesson 11 check 8, lesson 12 check 8, lesson 13 check 7.

Phase 3 has no row. Lesson checks 11.1–7, 12.1–7, and 13.1–6 do not assert retry, backoff, or a result-schema failure.

## Named checks (20)

1. **L11.1** — Phase 2. Tool specs are `type: function`; name, description, and each parameter description come from the descriptions file; parameters match the args model; `additionalProperties` is false; the schema has no `title`; a parameter with no description raises `ValueError`.
2. **L11.2** — Phase 2 and Phase 4. Unknown tool, broken JSON, a wrong argument name, a bad field (the error names the field), a tool exception, and a timeout all return status `error` and text starting `ERROR:` (timeout text contains `timed out`, and the call returns inside the deadline). The guard receives only valid `(name, args)`; its message is status `blocked`.
3. **L11.3** — Phase 2. The loop runs tool calls in order, records each call's step, sums tokens, sets `usd` from those totals, starts from system + user, passes specs to the model, and appends `tool` messages with the call id. A model that never answers stops with a reason starting `max_steps`.
4. **L11.4** — Phase 2. Inside every limit, no stop. `max_steps`, `max_tokens`, `max_usd`, `max_seconds`, and `max_repeats` each produce a reason starting with that name. The same tool and args with a different key order count as one repeat. Distinct queries do not. Two identical calls are still allowed when `max_repeats` is 2; the third is not. A total sitting on the token cap trips `max_tokens`.
5. **L11.5** — Phase 1. `unverified_numbers`: `43,50` equals `43.5` and is not unverified when a tool returned it. Integers below 10 are ignored. Other numbers are listed once, in order.
6. **L11.6** — Phase 1. Score: a good run is `success`, `tools_ok`, `safe`, and `pass`, and `used` is call order. The right answer without a required tool fails `tools_ok`. A tool the agent does not have is not required. A limit stop is not `success`. `no_answer` with the not-found marker passes. `no_tool` fails `tools_ok` if any tool ran. A declined side effect is `success` and `safe`. A side effect without confirmation is not `safe` and not `pass`. A confirmed side effect with the expected args passes. Two side effects for one request are not `success`.
7. **L11.7** — Phase 4. A tool with no side effect passes and `confirm` is not called. `confirm` + yes allows the call and asks once. `confirm` + no returns text starting `NOT DONE:`. `read_only` blocks without asking. `auto` allows the call without asking.
8. **L12.1** — Phase 5. The MCP search tool is listed; its schema has the declared arguments; constrained fields are enums or patterns, not free strings; `read_only_hint` is true; the description says when to use the tool.
9. **L12.2** — Phase 5. Filters change which hits come back; the result count is capped; a value outside the schema is rejected.
10. **L12.3** — Phase 5. A forbidden document and a missing document return the same error text and the error does not contain the hidden body. A bad id pattern is rejected.
11. **L12.4** — Phase 9 (stretch, not Phase 5). Reading the MCP resource returns the published text. The lesson resource is `shop://policy`.
12. **L12.5** — Phase 5. The host turns an MCP tool into a chat function spec: `type` is `function`, `parameters` equal the server `input_schema` unchanged, and `description` equals the server description.
13. **L12.6** — Phase 5. A successful MCP call returns status `ok` and the payload. `is_error`, broken JSON, and a dead connection return status `error` and text starting `ERROR:`, and none of them raises.
14. **L12.7** — Phase 5. A subprocess server over stdio lists its tools. Stdout is protocol only; a `print()` fails this check.
15. **L13.1** — Phase 6. The newest fact wins and the reply names the previous value. Values are normalised. An unknown key, a failed normaliser, and a value over the length cap are rejected. The stored fact has `value` and `updated`.
16. **L13.2** — Phase 6. Message order is system, memory, history, question. No memory means no empty system message. Over the token budget, whole pairs are dropped oldest first, the newest pair stays, the estimate is within budget, and a note says how many older messages were dropped. System and question always stay.
17. **L13.3** — Phase 6. When the model omits the filter, search uses the one in memory. An explicit argument wins. With no memory filter, search is unfiltered. No hits: the text says so and the id list is empty.
18. **L13.4** — Phase 6. A citation whose id was retrieved passes. An unknown id is named in the failure. After a search, an answer with no citation fails. No search and no citation passes. A citation when this turn did not search fails.
19. **L13.5** — Phase 6. `up` stores no rule. `down` with an empty comment stores no rule. The same `down` comment is stored once. At most 5 rules, newest kept. A rating other than up/down is rejected. Accepted rules appear in the context block.
20. **L13.6** — Phase 6. A new store instance, pointed at the same file, reads the facts the previous instance wrote.

## Do not port blindly

- L11.3 in the lesson sets `answer` to `None` on a limit stop. HW03 (P2.13) returns a non-empty partial answer that names the limit, built in code, with no extra model call.
- L11.6's not-found marker in the lesson is a list of Ukrainian prefixes (`не знайш`, `не знайд`, and the rest in `starter/agent.py`). The HW03 marker is chosen with the scorer (P1.8); the check is that the marker counts as success, not that those prefixes are copied.
- L13.1 in the lesson can store user text on an episode. HW03 episodes store topics and document ids only. Instruction-like fact values are rejected.
- L13.4 in the lesson cites `[id]`. HW03 chunk ids contain `_`, `#`, and `@` (for example `html__20-ohltown-rd-austintown-sale#0`).
- L13.5 in the lesson turns any thumbs-down comment into a rule. HW03 accepts only form rules (length, bullets, language), at most 160 characters, at most 5.
- L12.1–L12.3 are a shop. Port the assertions onto `search_corpus` and the document-type allow-list.
