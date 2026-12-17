"""USD for a run the provider did not account. Public API: `abort_usd`."""

from src.agent.adapters.llm_litellm import usd_cost


def abort_usd(question: str, drafted: str, *, price_in: float, price_out: float) -> float:
    """Charge one token per character at the configured prices.

    A character is more than a typical tokenizer, so the charge is higher than
    the usual count. Input is at least one token. Output is every draft
    character already sent, including text a later clear removed.
    """
    return usd_cost(max(len(question), 1), len(drafted), price_in, price_out)
