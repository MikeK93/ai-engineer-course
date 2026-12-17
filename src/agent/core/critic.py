"""Citation check before the user sees the answer. Public API: `critic`, `extract_citations`, `load_critic_messages`.

Cited ids must appear in this request's Evidence. After passages were retrieved,
an answer with no citation is rejected once so the model can retry. Retry wording lives
under `prompts/agent/critic/<version>/`, not in this module.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from src.agent.domain.evidence import Evidence

# [S1] labels, or chunk ids that use _, #, or @ (HW02/HW03 shapes).
# A bracket may wrap the id ("chunk id: pdfs__doc#abc"); the id itself is what must match evidence.
_BRACKET = re.compile(r"\[([^\]]+)\]")
_S_LABEL = re.compile(r"^S\d+$", re.IGNORECASE)
_CHUNKISH = re.compile(r"[_#@]")
_CHUNK_ID = re.compile(r"[A-Za-z0-9][\w.@-]*[#@][\w.@-]*")
_PROMPTS = Path(__file__).resolve().parents[3] / "prompts" / "agent" / "critic"
_VERSION = re.compile(r"[A-Za-z0-9._-]+")


@dataclass(frozen=True)
class CriticMessages:
    """Model-facing retry lines. `{cid}` is filled for an unknown citation."""

    unknown: str
    missing: str


def load_critic_messages(version: str = "v1", directory: Path | None = None) -> CriticMessages:
    """Load `unknown.txt` and `missing.txt` for one critic prompt version."""
    if not _VERSION.fullmatch(version):
        raise ValueError(f"unknown critic version {version!r}")
    root = (directory or _PROMPTS) / version
    unknown = root / "unknown.txt"
    missing = root / "missing.txt"
    if not unknown.is_file() or not missing.is_file():
        raise ValueError(f"critic prompts not found under {root}")
    return CriticMessages(
        unknown=unknown.read_text(encoding="utf-8").strip(),
        missing=missing.read_text(encoding="utf-8").strip(),
    )


def extract_citations(answer: str, labels: dict[str, str] | None = None) -> list[str]:
    """Bracketed citations in order. `S1` resolves through `labels` when provided."""
    labels = labels or {}
    found: list[str] = []
    for raw in _BRACKET.findall(answer):
        token = raw.strip()
        if _S_LABEL.fullmatch(token):
            resolved = labels.get(token) or labels.get(token.upper()) or labels.get(token.lower())
            if resolved:
                found.append(resolved)
            else:
                found.append(token)
            continue
        ids = _CHUNK_ID.findall(token)
        if ids:
            found.extend(ids)
            continue
        if _CHUNKISH.search(token) or "__" in token:
            found.append(token)
    return found


def critic(
    answer: str,
    evidence: Evidence,
    messages: CriticMessages | None = None,
) -> str | None:
    """None when the answer is fine; otherwise a short retry instruction for the model."""
    texts = messages or load_critic_messages()
    cited = extract_citations(answer, evidence.labels)
    for cid in cited:
        if cid not in evidence.chunk_ids:
            return texts.unknown.format(cid=cid)
    if evidence.searched and not cited:
        return texts.missing
    return None
