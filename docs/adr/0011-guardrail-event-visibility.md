# Brokers and admins read guardrail events at different depth

A guardrail event is an injection rejection, a **PII Mask**, or an untrusted quote. A **Broker** sees only time, kind, **Listing**, and outcome for their own **Listings**, with no question text and no **Session**. **Admin** sees every event, including the triggering question and the full **Session** transcript, while email, phone, and tax id stay masked and secrets are absent; **Investor**s see no guardrail events and there is no separate lab page.

## Considered Options

- Nobody can read the triggering question or the **Session** transcript.