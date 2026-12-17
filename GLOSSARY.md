# Real-estate agent system

The course project: a corpus-backed agent for commercial real-estate questions, wrapped for multi-client use. Terms below are the shared language for Blocks 1–4. Implementation details stay out of this file.

## Agent core (Blocks 1–3)

**Agent Loop**:
The request-scoped reasoning cycle that calls the model and tools until it stops with an answer, a confirm pause, or a limit.
_Avoid_: orchestrator, runner, chat session (those are wiring or HTTP concepts)

**Trace**:
The structured record of one **Agent Loop** run: steps, tool calls, tokens, cost, stop reason, and answer.
_Avoid_: log line, span (a span is one stage inside a trace)

**Session**:
Short-term conversation state (history plus optional memory) for one client conversation. Not the same as an HTTP **Job**.

**Guard**:
The code policy that decides whether a side-effect tool may run, must ask a human, or is denied. A sentence in a prompt is not a **Guard**.
_Avoid_: safety filter, moderation (those are **Guardrails**)

**Confirm**:
A yes/no decision by the **Investor** who asked, required before a side-effect tool runs. The **Broker** does not make this decision. The loop may pause (`stop=confirm`) and later **Resume**.

**Resume**:
Continuing a paused **Agent Loop** after a **Confirm** decision, using the same pending call.

**Limits**:
Hard caps on one run: steps, tokens, USD, wall time, per-call time, and repeat tool calls.

**MCP Server**:
The separate process that owns corpus search and optional write tools, with its own role and confirmation policy. The agent never imports its internals.

## Production gateway (Block 4 / HW04)

**Gateway**:
The HTTP edge in front of the existing agent: auth, rate limits, cache, streaming, jobs, and guardrails. It wraps Blocks 1–3; it does not replace the **Agent Loop**.
_Avoid_: API layer used as a synonym for the whole system; BFF

**API Key**:
The **Gateway** credential bound to one **User**, used for **Rate Limit** and **Key Budget**. It is not the **User**'s password and not a model provider key.

**Rate Limit**:
A fixed-window cap on how many **Gateway** requests one **API Key** may send. Exceeding it yields HTTP 429 with Retry-After.

**Key Budget**:
A daily cap in tokens or USD charged to one **API Key**, tracked from real usage on **Trace** (and embeddings when counted).

**Response Cache**:
An exact-key store of a successful **Gateway** answer, matched on every input that changes that answer. Errors, confirm pauses, and multi-turn replies are not stored. Distinct from **Semantic Cache**.
_Avoid_: memo

**Semantic Cache**:
A store of prior successful answers found by similarity of the question, with the same skip rules as **Response Cache**. Distinct from the exact-key **Response Cache**.
_Avoid_: vector cache

**Job**:
A long-running **Gateway** unit of work accepted with HTTP 202 and a job id, with status readable later. Distinct from a multi-turn **Session**.

**Guardrail**:
An input or output check (PII mask, injection scan, output-shape check) that runs around the **Agent Loop**. Distinct from **Guard** (side-effect policy).

**Guardrail Event**:
A retained record when a **Guardrail** rejects injection, applies a **PII Mask**, or flags an untrusted quote.
**Investor**s see none; a **Broker** sees a short summary for their own **Listings**; **Admin** sees the question and **Session** with **PII** still masked.

**PII Mask**:
Replacement of email, US and EU telephone numbers, and assignment cases +380 and ІПН, before the model sees text and before logs or a **Trace** are written.

**Lethal Trifecta**:
The combination of private data, untrusted content, and an outbound channel. The threat model states which legs exist here and how the system breaks the combination.

**Fallback**:
What the **Gateway** or LLM adapter does when the primary model provider times out or returns 5xx: switch provider/model or degrade honestly, without a bare 500.

**TTFT**:
Time from a **Gateway** request to the first live **Draft Answer** fragment received by the client. Distinct from time to first **Turn Progress**, model-side first-delta latency, and end-to-end latency.

**Draft Answer**:
Provisional answer text visible during a live turn. A later tool call or citation check may invalidate it; it is not part of committed **Session** history.

**Final Answer**:
The committed answer at the end of a successful turn. It can still be **Unverified**.

**Unverified**:
A **Final Answer** the citation critic still flags after its retry. This is a citation outcome, not a lifecycle state like **Draft Answer**.

**Turn Progress**:
A client-visible update about work in flight, such as a tool starting or finishing. It is not answer text.

**Golden Signals**:
The four ops metrics the **Gateway** exposes: latency, traffic, errors, and saturation (limits, queue, **Key Budget** used).

## People and catalog

**User**:
A person who has an account.

**Sign-in**:
The username and password that prove a **User**.
_Avoid_: API key

**Guest**:
A person with no account, and not a **User**.

**Investor**:
A **User** role.
_Avoid_: Buyer, buyer analyst

**Broker**:
A **User** role.
_Avoid_: Desk

**Admin**:
A **User** role held by a different person from a **Broker**.

**Listing**:
A property owned by exactly one **Broker** or **Admin** — the account that submitted its **Source Document**. It holds the extracted schema (name, deal type, property type, other type, total price, size in square feet, condition, region, postal code, amenities, and seller) and the broker card (address, city, price, NOI, cap rate, size, and as-of) that the owner corrects before the **Listing** is in the **Catalog**; the same street address may exist as two **Listings** under two owners. Submitting that **Source Document** again replaces extracted values on this **Listing**; values the extraction does not state, and whether the **Listing** is in the **Catalog**, stay as they are.

**Source Document**:
The file or one-time HTML snapshot a **Broker** or **Admin** submitted, from which **Listings** are drawn for that account.

**Catalog**:
The published **Listings** **Investors** search.

**Watchlist**:
The **Listings** one **Investor** has saved.
_Avoid_: favourite, favorite

**Search**:
A filter over the **Catalog** that returns matching **Listings** without running an **Agent Loop**.

**Ask**:
A question answered with a citation or an abstain, without proposing a side-effect tool. Only a **Listing Thread** may end in **Confirm**.

**Listing Thread**:
A **Session** scoped to one **Listing**; exactly one exists for each **Investor** and that **Listing**.

**More-details Request**:
A confirmed **Investor** action on a **Listing** that asks the owning **Broker** or **Admin** for more detail. After **Confirm** Allow it is a read-only record for that owner, who cannot reply or close it; a denial leaves no record.
_Avoid_: ticket

**Offer**:
Price and financing terms an **Investor** proposes on a **Listing**. After **Confirm** Allow it is a read-only record for the owning **Broker** or **Admin**, who cannot reply or close it; a denial leaves no record.
_Avoid_: ticket
