"""Investor Allow for a stored write. Public API: `allow_answer`, `confirm_reply`.

Calls `Guard.decide` and does not call `perform` or `resume`.
`confirmed_by_server` is why the guard does not ask a second time.
"""

from collections.abc import Mapping

from src.agent.core.guard import Guard

_WRITES = frozenset({"request_more_details", "submit_offer"})


def allow_answer(tool: str, choice: bool) -> bool:
    """False unless the investor chose yes and the guard allows that tool."""
    if not choice or tool not in _WRITES:
        return False
    guard = Guard("confirm", set(_WRITES), confirmed_by_server=set(_WRITES))
    return guard.decide(tool) == "allow"


def confirm_reply(tool: str, args: Mapping[str, object], *, sent: bool) -> str:
    """Plain transcript sentence. Names only arguments that are on the card."""
    if tool == "submit_offer":
        return _offer_reply(args, sent=sent)
    if tool == "request_more_details":
        return _details_reply(args, sent=sent)
    extra = _extras(args, set())
    lead = "Sent the action" if sent else "The action was not sent"
    return _finish(f"{lead}. {extra}" if extra else lead)


def _offer_reply(args: Mapping[str, object], *, sent: bool) -> str:
    detail = _offer_detail(args)
    if sent:
        if not detail:
            return "Submitted the offer."
        if detail.startswith(("for ", "at ")):
            return _finish(f"Submitted the offer {detail}")
        return _finish(f"Submitted the offer, {detail}")
    if not detail:
        return "The offer was not sent."
    if detail.startswith(("for ", "at ")):
        return _finish(f"The offer {detail}, was not sent")
    return _finish(f"The offer was not sent, {detail}")


def _offer_detail(args: Mapping[str, object]) -> str:
    chunks: list[str] = []
    prop = _plain(args.get("property"))
    if prop:
        chunks.append(f"for {prop}")
    price = _plain(args.get("price")) if "price" in args else ""
    if price:
        chunks.append(f"at {price}")
    terms = _plain(args.get("terms"))
    extra = _extras(args, {"property", "price", "terms"})
    tail = [part for part in (f"terms {terms}" if terms else "", extra) if part]
    lead = " ".join(chunks)
    if lead and tail:
        return f"{lead}, {', '.join(tail)}"
    return lead or ", ".join(tail)


def _details_reply(args: Mapping[str, object], *, sent: bool) -> str:
    title = _plain(args.get("title"))
    body = _plain(args.get("body"))
    extra = _extras(args, {"title", "body"})
    lead = (
        "Sent the request for more details"
        if sent
        else "The request for more details was not sent"
    )
    text = f"{lead}: {title}" if title else lead
    for part in (body, extra):
        if not part:
            continue
        if not text.endswith("."):
            text += "."
        text += f" {part}"
    return _finish(text)


def _extras(args: Mapping[str, object], skip: set[str]) -> str:
    parts: list[str] = []
    for key, value in args.items():
        if key in skip:
            continue
        shown = _plain(value)
        if shown:
            parts.append(f"{key} {shown}")
    return ", ".join(parts)


def _plain(value: object) -> str:
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return str(value)
    if isinstance(value, int):
        return str(value)
    return " ".join(str(value).split())


def _finish(text: str) -> str:
    text = text.strip()
    if text.endswith("."):
        return text
    return f"{text}."
