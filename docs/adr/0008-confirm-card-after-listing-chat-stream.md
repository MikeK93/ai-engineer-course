# Confirm side-effect tools after the listing chat stream ends

In the listing chat, the agent may propose `request_more_details` or `submit_offer`. When it does, the live turn ends and a confirm card remains until the **Investor** who asked chooses Allow or Deny, even if they leave and return. The card shows the tool name and its arguments; Allow runs the tool and Deny runs nothing. The **Broker** does not confirm.

[ADR 0004](0004-live-answer-streaming.md) still governs one active turn per server-managed session and no replay of a dropped draft.

**Supersedes** [ADR 0004](0004-live-answer-streaming.md) Phase 3 only: *"reject explicit `confirm` and `auto` before opening the stream"* — the stream no longer must reject `confirm` before it opens; the `auto` rejection and every other rule in 0004 stay in force.