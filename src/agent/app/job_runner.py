"""Run one job from its Redis record. Public API: `run_job`, `project_job`, `ingest_extract`.

`ingest` stores an uploaded file or fetches a link once, extracts listings, and
indexes a PDF or HTML file into the corpus the running search reads. When
`extract` is passed, that schema is stored on the listing. The same normalized
text as a stored document does not write chunks again. It still runs `extract`
and replaces extracted fields on the existing listing; a null leaves the stored
value. The job then names this broker's listing for that document, or keeps a
new one when they have none, so they can publish it.
Changed text for the same locator is a new version. A PDF with no text layer
stops as `needs_ocr`. An `ocr` job runs OCR, then the same index path.
Question jobs keep the confirm path. This is the only runner.
"""

from __future__ import annotations

import base64
import uuid
from pathlib import Path
from types import SimpleNamespace

from collections.abc import Callable, Mapping

from src.agent.adapters.job_store import get, update

_REQUEUE_KINDS = {"ingest", "ocr"}
from src.agent.adapters.listing_schema import apply_schema, live_extract, upsert_schema
from src.agent.adapters.listing_store import DEFAULT_LISTING_DB, SqliteListingStore
from src.agent.app.http.utils.deps import _agent, _guard_question
from src.agent.core.listings import corpus_listing, extract_listings, missing_place
from src.agent.domain.checkpoint import LoopCheckpoint
from src.agent.domain.listing import Listing
from src.corpus_mcp.index_backend import OcrRequired, ingest_file, ocr_and_index

_ROOT = Path(__file__).resolve().parents[3]
_UPLOADS = _ROOT / "output" / "sources"


def _trace_item(trace) -> dict:
    item = {"stop": trace.stop, "answer": trace.answer}
    if trace.tool_calls:
        item["tool_status"] = trace.tool_calls[-1].status
    return item


def project_job(record: dict, source_row=None) -> dict:
    """Client view of a job. Omits questions, checkpoint, and effect_started."""
    status = record.get("status")
    pending_tool = record.get("pending_tool") if status == "needs_confirm" else None
    decision = record.get("decision") if status == "needs_confirm" else None
    view = {
        "id": record["id"],
        "kind": record["kind"],
        "status": status,
        "created": record.get("created"),
        "finished": record.get("finished"),
        "processed": record.get("processed", 0),
        "total": record.get("total", 0),
        "result": record.get("result"),
        "error": record.get("error"),
        "pending_tool": pending_tool,
        "decision": decision,
    }
    if record.get("source_id"):
        view["source_id"] = record["source_id"]
    source = source_view(record, source_row)
    if source is not None:
        view["source"] = source
    return view


def source_view(record: dict, source_row=None) -> dict | None:
    """Kind, locator, and whether the original file or URL can still be opened.

    The source row wins while it exists. After an already-stored no-op the row is
    gone and the snapshot on the job is what remains.
    """
    snap = record.get("source") if isinstance(record.get("source"), dict) else {}
    kind = getattr(source_row, "kind", None) or snap.get("kind")
    locator = getattr(source_row, "locator", None) or snap.get("locator")
    source_id = getattr(source_row, "id", None) or record.get("source_id")
    if not kind or not locator:
        return None
    locator = str(locator)
    external = kind == "link" and locator.startswith(("http://", "https://"))
    probe = source_row
    if probe is None and source_id:
        probe = SimpleNamespace(id=str(source_id), kind=str(kind), locator=locator)
    on_disk = stored_document(probe) is not None if probe is not None else False
    view = {"kind": kind, "locator": locator, "viewable": external or on_disk}
    if source_id:
        view["id"] = str(source_id)
    return view


def source_path(record: dict, source_row=None) -> tuple[str, Path] | None:
    """Filename and path when the stored upload is still on disk."""
    view = source_view(record, source_row)
    if view is None or not view.get("id"):
        return None
    probe = source_row or SimpleNamespace(
        id=view["id"], kind=view["kind"], locator=view["locator"]
    )
    path = stored_document(probe)
    if path is None:
        return None
    return view["locator"], path


async def _resume_paused(redis, env, llm, mcp, job_id: str, record: dict) -> dict | None:
    """Finish a needs_confirm pause when decision is set. Returns the record, or None to stop."""
    decision = record.get("decision")
    if not decision:
        return None
    if record.get("effect_started"):
        return await update(
            redis,
            job_id,
            status="error",
            error="side effect already started",
        )
    allowed = decision == "allow"
    if allowed:
        await update(redis, job_id, effect_started=True)
    checkpoint = LoopCheckpoint.model_validate(record["checkpoint"])
    agent = _agent(llm, env, mcp)
    trace = await agent.aresume_checkpoint(checkpoint, allowed)
    results = list(record.get("result") or [])
    results.append(_trace_item(trace))
    processed = int(record.get("processed") or len(results))
    return await update(
        redis,
        job_id,
        status="running",
        processed=processed,
        result=results,
        checkpoint=None,
        pending_tool=None,
        decision=None,
        effect_started=False,
    )


def _fetch(url: str) -> tuple[bytes, str]:
    """GET `url` once. The caller stores the body and does not retry a failure."""
    from urllib.request import urlopen

    with urlopen(url, timeout=30) as response:
        raw = response.read()
    return raw, raw.decode("utf-8", errors="replace")


def _kind(source) -> str | None:
    name = source.locator.lower().split("?", 1)[0]
    if source.kind == "link":
        return "html"
    if name.endswith(".pdf"):
        return "pdf"
    if name.endswith(".html") or name.endswith(".htm"):
        return "html"
    return None


def _pdf_bytes(body: str) -> bytes:
    compact = "".join(body.split())
    try:
        decoded = base64.b64decode(compact, validate=True)
    except ValueError:
        decoded = b""
    if decoded.startswith(b"%PDF"):
        return decoded
    try:
        raw = body.encode("latin-1")
    except UnicodeEncodeError:
        raw = b""
    if raw.startswith(b"%PDF"):
        return raw
    raise ValueError("upload is not a PDF")


def stored_document(source) -> Path | None:
    """The file ingest wrote for this source, when it is still on disk."""
    kind = _kind(source)
    if kind == "pdf":
        path = _UPLOADS / f"{source.id}.pdf"
    elif kind == "html":
        path = _UPLOADS / f"{source.id}.html"
    else:
        return None
    return path if path.is_file() else None


def _write_document(source, body: str, raw: bytes | None) -> Path | None:
    """A real file for `extract_pdf` / `extract_html`. Text cards stay in the source body."""
    kind = _kind(source)
    if kind is None:
        return None
    _UPLOADS.mkdir(parents=True, exist_ok=True)
    if kind == "pdf":
        path = _UPLOADS / f"{source.id}.pdf"
        path.write_bytes(_pdf_bytes(body))
        return path
    path = _UPLOADS / f"{source.id}.html"
    path.write_bytes(raw if raw is not None else body.encode("utf-8"))
    return path


def _version_of(store, source) -> str | None:
    """Corpus id of the earliest drop of this locator, when this broker already has one.

    shortcut: same broker and exact locator only. A matching hash still no-ops across brokers.
    """
    earlier = [
        row
        for row in store.sources_for(source.broker_id)
        if row.id != source.id and row.locator == source.locator
    ]
    if not earlier:
        return None
    first = min(earlier, key=lambda row: (row.submitted_at, row.id))
    return f"upload__{first.id}"


def _save_listings(store, source, body: str) -> None:
    for draft in extract_listings(body):
        store.save_listing(
            Listing(
                id=uuid.uuid4().hex,
                broker_id=source.broker_id,
                source_id=source.id,
                published=False,
                **draft,
            )
        )


def _save_one(store, source, draft: dict) -> str:
    listing_id = uuid.uuid4().hex
    store.save_listing(
        Listing(
            id=listing_id,
            broker_id=source.broker_id,
            source_id=source.id,
            published=False,
            **draft,
        )
    )
    return listing_id


def _owned_source(store, source, existing_doc: str | None):
    """This account's earlier copy of the corpus document, when one exists."""
    marker = "upload__"
    if not existing_doc or not existing_doc.startswith(marker):
        return None
    if existing_doc == f"{marker}{source.id}":
        return None
    earlier = store.source(existing_doc[len(marker) :])
    if earlier is None or earlier.broker_id != source.broker_id:
        return None
    return earlier


def _blank_place(store, listing_ids: list[str]) -> list[str]:
    if not listing_ids:
        return []
    row = store.listing(listing_ids[0])
    if row is None:
        return []
    return missing_place({"address": row.address, "city": row.city})


def _listings_from_text(store, source, text: str) -> None:
    """Card fields in a PDF live in the indexed text. The upload body is the file bytes."""
    if text.strip() and not _drafts(store, source):
        _save_listings(store, source, text)


def _drafts(store, source) -> list:
    return [row for row in store.for_broker(source.broker_id) if row.source_id == source.id]


def _listings_on_doc(store, source, existing_doc: str | None) -> list:
    """Listings this broker already drew from the corpus document with this text."""
    marker = "upload__"
    if not existing_doc or not existing_doc.startswith(marker):
        return []
    if existing_doc == f"{marker}{source.id}":
        return []
    earlier = store.source(existing_doc[len(marker) :])
    if earlier is None or earlier.broker_id != source.broker_id:
        return []
    return [row for row in store.for_broker(source.broker_id) if row.source_id == earlier.id]


def _held_by_other(store, source, existing_doc: str | None) -> bool:
    """Another account already has a listing for this document.

    shortcut: only an upload__ id names that account. A pipeline doc id has no owner; upgrade when listings store the corpus doc id.
    """
    marker = "upload__"
    if not existing_doc or not existing_doc.startswith(marker):
        return False
    if existing_doc == f"{marker}{source.id}":
        return False
    earlier = store.source(existing_doc[len(marker) :])
    if earlier is None or earlier.broker_id == source.broker_id:
        return False
    return any(row.source_id == earlier.id for row in store.for_broker(earlier.broker_id))


def _listings_for_same_body(store, source) -> list:
    if not source.body:
        return []
    ids = {
        row.id
        for row in store.sources_for(source.broker_id)
        if row.id != source.id and row.body == source.body
    }
    if not ids:
        return []
    return [row for row in store.for_broker(source.broker_id) if row.source_id in ids]


def _listings_for_same_card(store, source, drafts: list) -> list:
    """This broker's other listing with the same address and city.

    shortcut: address plus city only. A blank address is not reused; upgrade when listings store the corpus doc id.
    """
    wanted = {(row.address, row.city) for row in drafts if row.address}
    if not wanted:
        return []
    draft_ids = {row.id for row in drafts}
    return [
        row
        for row in store.for_broker(source.broker_id)
        if row.id not in draft_ids and (row.address, row.city) in wanted
    ]


def _resolve_duplicate(store, source, existing_doc: str | None, text: str) -> tuple[list[str], bool]:
    """Listing ids for this document, and whether the new source stays.

    A listing already on the corpus document (or the same file, or the same card)
    is the one to publish. Otherwise a listing drawn from the text is kept.
    """
    prior = _listings_on_doc(store, source, existing_doc) or _listings_for_same_body(store, source)
    if prior:
        return [row.id for row in prior], False
    _listings_from_text(store, source, text)
    drafts = _drafts(store, source)
    same = _listings_for_same_card(store, source, drafts)
    if same:
        return [row.id for row in same], False
    if drafts:
        return [row.id for row in drafts], True
    draft = corpus_listing(text)
    if draft is None:
        return [], False
    home = _owned_source(store, source, existing_doc) or source
    saved = _save_one(store, home, draft)
    return [saved], home.id == source.id


async def _already_stored(
    redis,
    store,
    job_id: str,
    source,
    document: Path | None,
    existing_doc: str | None,
    text: str,
    extract=None,
) -> tuple[dict, dict]:
    """The normalized text is already in the corpus. Refresh this broker's listing.

    Kind and locator stay on the job. An uploaded file stays on disk so it can still
    be opened. A dropped link's fetched copy is removed. The corpus copy stays one.
    """
    listing_ids, keep = _resolve_duplicate(store, source, existing_doc, text)
    other = _held_by_other(store, source, existing_doc)
    snap = {"kind": source.kind, "locator": source.locator}
    if not keep:
        store.delete_source(source.id)
        if document is not None and source.kind == "link":
            document.unlink(missing_ok=True)
    _refresh_stored(store, listing_ids, text, extract)
    blank = _blank_place(store, listing_ids)
    result = {"already_stored": True, "listing_ids": listing_ids}
    if blank:
        result["missing"] = blank
    if other:
        result["held_by_other"] = True
    await update(
        redis,
        job_id,
        status="done",
        processed=1,
        result=result,
        source=snap,
    )
    return snap, result


def _refresh_stored(store, listing_ids: list[str], text: str, extract) -> None:
    """Schema extraction replaces values on these listings. Does not insert a row."""
    if extract is None or not listing_ids or not str(text or "").strip():
        return
    try:
        found = extract(text)
    except Exception:
        # shortcut: schema extract errors leave the stored row, upgrade when ingest should retry extraction without reindexing.
        return
    if found is None:
        return
    for listing_id in listing_ids:
        row = store.listing(listing_id)
        if row is None:
            continue
        store.save_listing(upsert_schema(row, found))


def _stamp_schema(store, source, text: str, extract) -> None:
    """Schema fields on this source's unpublished listing."""
    if extract is None or not str(text or "").strip():
        return
    try:
        found = extract(text)
    except Exception:
        # shortcut: schema extract errors leave the card row, upgrade when ingest should retry extraction without reindexing.
        return
    if found is None:
        return
    open_rows = [row for row in _drafts(store, source) if not row.published]
    if not open_rows:
        if any(row.published for row in _drafts(store, source)):
            return
        store.save_listing(
            apply_schema(None, found, broker_id=source.broker_id, source_id=source.id)
        )
        return
    for row in open_rows:
        store.save_listing(
            apply_schema(row, found, broker_id=row.broker_id, source_id=row.source_id)
        )


async def _ingest(redis, env, job_id: str, record: dict, extract=None) -> None:
    """Store the file or fetch the link, insert listings, and index PDF or HTML."""
    if record.get("status") in {"error", "done"}:
        return
    store = SqliteListingStore(env.get("LISTING_DB") or DEFAULT_LISTING_DB)
    source = store.source(str(record.get("source_id") or ""))
    if source is None:
        await update(redis, job_id, status="error", error="missing source")
        return
    await update(redis, job_id, status="running")
    body = source.body
    raw: bytes | None = None
    if source.kind == "link" and not body:
        try:
            raw, body = _fetch(source.locator)
        except Exception as exc:
            await update(redis, job_id, status="error", error=str(exc))
            return
    elif source.kind == "file" and not body:
        body = record.get("upload") or ""
    if body != source.body:
        source = source.model_copy(update={"body": body})
        store.save_source(source)
    document = _write_document(source, body, raw)
    if not _drafts(store, source):
        _save_listings(store, source, body)
    if document is None:
        await update(redis, job_id, status="done", processed=1)
        return
    try:
        added, existing_doc, text = ingest_file(
            document,
            doc_id=f"upload__{source.id}",
            title=Path(source.locator.split("?", 1)[0]).stem or source.id,
            env=env,
            version_of=_version_of(store, source),
        )
    except OcrRequired as exc:
        await update(
            redis,
            job_id,
            status="needs_ocr",
            error=None,
            result={
                "ocr_required": True,
                "source_id": source.id,
                "pages": exc.pages,
            },
        )
        return
    except Exception as exc:
        await update(redis, job_id, status="error", error=str(exc))
        return
    if added == 0:
        await _already_stored(
            redis, store, job_id, source, document, existing_doc, text, extract
        )
        return
    _listings_from_text(store, source, text)
    _stamp_schema(store, source, text, extract)
    await update(redis, job_id, status="done", processed=1)


async def _ocr(redis, env, job_id: str, record: dict, extract=None) -> None:
    """OCR the file ingest stored, then chunk and upsert it."""
    if record.get("status") in {"error", "done"}:
        return
    store = SqliteListingStore(env.get("LISTING_DB") or DEFAULT_LISTING_DB)
    source = store.source(str(record.get("source_id") or ""))
    if source is None:
        await update(redis, job_id, status="error", error="missing source")
        return
    document = _UPLOADS / f"{source.id}.pdf"
    if not document.is_file():
        await update(redis, job_id, status="error", error="missing document")
        return
    await update(redis, job_id, status="running")
    try:
        added, existing_doc, text = ocr_and_index(
            document,
            doc_id=f"upload__{source.id}",
            title=Path(source.locator.split("?", 1)[0]).stem or source.id,
            env=env,
            version_of=_version_of(store, source),
        )
    except Exception as exc:
        await update(redis, job_id, status="error", error=str(exc))
        parent = record.get("ingest_job_id")
        if parent:
            try:
                await update(redis, parent, error=str(exc))
            except KeyError:
                return
        return
    if added == 0:
        snap, result = await _already_stored(
            redis, store, job_id, source, document, existing_doc, text, extract
        )
        parent = record.get("ingest_job_id")
        if parent:
            try:
                await update(
                    redis,
                    parent,
                    status="done",
                    processed=1,
                    error=None,
                    result=result,
                    source=snap,
                )
            except KeyError:
                return
        return
    _listings_from_text(store, source, text)
    _stamp_schema(store, source, text, extract)
    await update(redis, job_id, status="done", processed=1)
    parent = record.get("ingest_job_id")
    if parent:
        try:
            await update(redis, parent, status="done", processed=1, error=None, result=None)
        except KeyError:
            return


def ingest_extract(env: Mapping[str, str] | None = None):
    """`live_extract` when OpenRouter is configured; else skip schema like a failed extract."""
    from src.agent.app.config import load_agent_config

    if load_agent_config(env).api_key is None:
        return None
    return live_extract


async def requeue_job(redis, job_id: str) -> dict:
    """Reset a failed job or a finished ingest/ocr job to `pending` for another queue pass.

    Does not change ingest indexing or listing logic; `run_job` handles the next attempt.
    """
    record = await get(redis, job_id)
    if record is None:
        raise KeyError(job_id)
    if record.get("effect_started"):
        raise ValueError("side effect already started")
    status = record.get("status")
    kind = str(record.get("kind") or "")
    if status == "error":
        return await update(redis, job_id, status="pending", error=None)
    if status == "done" and kind in _REQUEUE_KINDS:
        return await update(
            redis,
            job_id,
            status="pending",
            error=None,
            result=None,
            processed=0,
        )
    raise ValueError("not retriable")


async def run_job(
    redis,
    env,
    llm,
    mcp,
    job_id: str,
    extract: Callable[[str], object] | None = None,
) -> None:
    """Ingest stores and extracts. OCR finishes a scanned PDF. Other kinds resume a confirm, then run questions.

    `extract` is `(text) -> RealEstateListing` from wiring (`live_extract`). Tests pass a fake.
    """
    record = await get(redis, job_id)
    if record is None:
        return
    if record.get("kind") == "ingest":
        await _ingest(redis, env, job_id, record, extract)
        return
    if record.get("kind") == "ocr":
        await _ocr(redis, env, job_id, record, extract)
        return
    if record.get("status") == "done":
        return
    if record.get("status") == "needs_confirm":
        record = await _resume_paused(redis, env, llm, mcp, job_id, record)
        if record is None or record.get("status") == "error":
            return
    questions = list(record.get("questions") or [])
    results = list(record.get("result") or [])
    await update(redis, job_id, status="running")
    for index, question in enumerate(questions, start=1):
        if index <= len(results):
            continue
        try:
            agent = _agent(llm, env, mcp)
            trace = await agent.arun(_guard_question(question))
        except Exception as exc:
            results.append({"error": str(exc)})
            await update(redis, job_id, processed=index, result=results)
            continue
        if trace.stop == "confirm":
            pending = agent.pending
            checkpoint = agent.export_checkpoint()
            await update(
                redis,
                job_id,
                status="needs_confirm",
                processed=index,
                result=results,
                checkpoint=checkpoint.model_dump(),
                pending_tool={"name": pending.name, "args": dict(pending.args)} if pending else None,
                decision=None,
                effect_started=False,
            )
            return
        results.append(_trace_item(trace) if trace.stop == "answer" else {"error": trace.stop, "stop": trace.stop})
        await update(redis, job_id, processed=index, result=results)
    await update(redis, job_id, status="done", result=results)
