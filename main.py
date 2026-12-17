import argparse
import json
import sys
from dataclasses import replace
from pathlib import Path

from src.config import PDFS, ROOT, golden_path, latest_prompt_version, load_config, model_tag, model_variants
from src.documents import extract_text, list_sources


def _golden_sources(version: str | None = None) -> list[str]:
    rows = json.loads(golden_path(version).read_text(encoding="utf-8"))
    return [r["source_file"] for r in rows if r["source_file"] != "SCHEMA"]


def _score(run_dir: Path, golden_version: str | None = None) -> None:
    from src.evaluate import evaluate, write_report

    try:
        write_report(run_dir, evaluate(run_dir, golden_version))
        print(f"Report: {run_dir / 'report.md'}")
    except ValueError:
        print("No golden-set documents in this run; skipping scoring")


def cmd_extract(_):
    for name in list_sources():
        pages = extract_text(PDFS / name)
        print(f"{len(pages):4} pages  {name}")


def _with_input(cfg, input_mode: str | None):
    if not input_mode:
        return cfg
    return replace(cfg, input_mode=input_mode, name=f"{cfg.name}_{input_mode}")


def cmd_run(args):
    from src.pipeline import run

    cfg = _with_input(load_config(args.config), args.input)
    if args.prompt:
        prompt = latest_prompt_version() if args.prompt == "latest" else args.prompt
        cfg = replace(cfg, prompt_version=prompt, name=f"{cfg.name}_{prompt}")
    sources = _golden_sources(args.golden_version) if args.golden else list_sources()
    if args.limit:
        sources = sources[: args.limit]
    out = run(cfg, sources)
    print(f"Results: {out}")
    _score(out, args.golden_version)


def cmd_eval(args):
    from src.evaluate import evaluate, write_report

    run_dir = Path(args.run_dir)
    write_report(run_dir, evaluate(run_dir, args.golden_version))
    print((run_dir / "report.md").read_text(encoding="utf-8"))


def cmd_grid(args):
    from src.pipeline import run

    config_paths = args.configs or sorted(str(p) for p in (ROOT / "configs").glob("*.yaml"))
    sources = list_sources() if args.all else _golden_sources(args.golden_version)
    if args.limit:
        sources = sources[: args.limit]
    for path in config_paths:
        base = _with_input(load_config(path), args.input)
        models = model_variants(base.model_env)
        prompts = [latest_prompt_version() if p == "latest" else p for p in args.prompts or []]
        for model in models:
            tagged = base if len(models) == 1 else replace(base, model=model, name=f"{base.name}_{model_tag(model)}")
            for prompt in prompts or [tagged.prompt_version]:
                cfg = tagged if not prompts else replace(tagged, prompt_version=prompt, name=f"{tagged.name}_{prompt}")
                print(f"\n== {cfg.name}: {cfg.model} | {cfg.input_mode} | {cfg.prompt_version} | t={cfg.temperature} top_p={cfg.top_p}")
                out = run(cfg, sources)
                _score(out, args.golden_version)
    print("\nDone. Build the summary with: python main.py report --all")


def cmd_report(_):
    from src.report import build_report

    print(f"Updated {build_report()}")


# --- RAG pipeline commands (tasks/hw02-plan.md). Stubs until their phase lands. ---
def cmd_ingest(args):
    from src.rag.config import IngestPaths
    from src.rag.ingest import ingest, summarize
    from src.rag.meta import load_catalogs

    paths = IngestPaths()
    catalog = None
    if args.sources:
        if not args.out:
            raise SystemExit("ingest --sources requires --out (write md/manifests away from the default data/)")
        roots = [Path(p.strip()) for p in args.sources.split(",") if p.strip()]
        if not roots:
            raise SystemExit("ingest --sources needs at least one data root")
        catalog = load_catalogs([(root, root / "doc_meta.yaml") for root in roots])
    if args.out:
        out = Path(args.out)
        paths = replace(paths, md=out / "md", manifest=out / "manifest.json",
                        manifest_dir=out / "manifests", audit_dir=out / "audit")
    manifest = ingest(
        full=args.full, workers=args.workers, only=args.only, paths=paths, catalog=catalog,
    )
    print(summarize(manifest))
    print(f"Details: {paths.manifest} (also in {paths.manifest_dir}) and the newest file in {paths.audit_dir}")
    if any(f["status"] == "error" for f in manifest["files"].values()):
        raise SystemExit(1)


def cmd_ocr(args):
    from src.rag.ocr import run_ocr

    report = run_ocr(only=args.only, limit=args.limit)
    print(f"{report['done']} pages OCRed ({report['empty']} found no text), {report['pending']} still pending. "
          "Now run `python main.py ingest` to merge them.")


def cmd_chunk(args):
    from src.rag.chunk import chunk_corpus
    from src.rag.config import ChunkPaths

    paths = ChunkPaths()
    if args.md:
        paths = replace(paths, md=Path(args.md))
    if args.out:
        out = Path(args.out)
        paths = replace(
            paths,
            chunks=out / "chunks.jsonl",
            summary=out / "chunks_manifest.json",
            summary_dir=out / "manifests",
            manifest=out / "manifest.json",
        )
    summary = chunk_corpus(paths=paths, only=args.only)
    print(f"{summary['n_chunks']} chunks ({summary['n_boilerplate']} boilerplate, {summary['n_ocr']} from OCR pages, "
          f"{summary['n_page_sections']} with a page section), max {summary['max_tokens']} tokens")
    print(f"Written: {paths.chunks} and {paths.summary}")
    if summary["over_cap"]:
        print(f"{len(summary['over_cap'])} chunks are over the cap, for example {summary['over_cap'][:3]}")
        raise SystemExit(1)


def cmd_chunk_compare(args):
    from measurements.chunking.compare import TARGETS, compare_chunkers

    config = Path(args.config) if args.config else TARGETS
    print(compare_chunkers(config=config))
    print(f"Compared the documents in {config}. Also written to output/chunk-compare.md")


def cmd_index(args):
    from src.rag.config import IndexPaths
    from src.rag.embed import Embedder
    from src.rag.index import build_index, open_client
    from src.rag.store import read_jsonl

    paths = IndexPaths()
    if args.chunks or args.index:
        paths = replace(
            paths,
            chunks=Path(args.chunks) if args.chunks else paths.chunks,
            index=Path(args.index) if args.index else paths.index,
        )
    if not paths.chunks.is_file():
        raise SystemExit(f"{paths.chunks} not found. Run `python main.py chunk` first.")
    chunks = read_jsonl(paths.chunks)
    n = build_index(chunks, Embedder(cache=paths.embedding_cache), open_client(paths.index))
    print(f"{n} chunks indexed in {paths.index} (vectors cached in {paths.embedding_cache}). "
          "BM25 is rebuilt in memory from chunks.jsonl on every search.")


def cmd_ask(args):
    from datetime import datetime, timezone

    from src.rag.answer import answer_question, answers_path
    from src.rag.answer_cache import open_answer_cache
    from src.rag.config import IndexPaths
    from src.rag.index import Filters
    from src.rag.retrieve import load_retriever

    paths = IndexPaths()
    if not paths.index.exists():
        raise SystemExit(f"{paths.index} not found. Run `python main.py index` first.")
    sys.stdout.reconfigure(errors="replace")
    filters = Filters(doc_types=tuple(args.doc_type) if args.doc_type else None, as_of_min=args.as_of_min,
                      include_boilerplate=args.include_boilerplate, include_skip=args.include_skip)
    log_path = Path(args.log) if args.log else answers_path(datetime.now(timezone.utc))
    retriever = load_retriever(paths, log=print)
    result = answer_question(
        args.question, retriever=retriever, config=args.config, filters=filters, k=args.k,
        cache=open_answer_cache(retriever.embedder.embed_query), log_path=log_path, log=print)
    print(json.dumps(result.to_log(), ensure_ascii=False, indent=2))
    print(f"Log: {log_path}")


def cmd_lint_testset(_args):
    from src.rag_eval.lint import run

    raise SystemExit(run())


def cmd_agent_lint(_args):
    from src.agent.app.cli import agent_lint

    raise SystemExit(agent_lint())


def cmd_mcp_server(args):
    import os

    if getattr(args, "http", False):
        os.environ["CORPUS_MCP_TRANSPORT"] = "http"
    if getattr(args, "host", None):
        os.environ["CORPUS_MCP_HOST"] = args.host
    if getattr(args, "port", None) is not None:
        os.environ["CORPUS_MCP_PORT"] = str(args.port)
    from src.corpus_mcp.server import main as serve

    serve()


def cmd_trace(args):
    from src.agent.app.cli import trace_last

    if not args.last:
        print("pass --last to print the newest request", file=sys.stderr)
        raise SystemExit(2)
    code = trace_last()
    if code:
        raise SystemExit(code)


def cmd_api(args):
    from src.agent.app.cli import serve_api

    serve_api(host=args.host, port=args.port)


def cmd_job_worker(args):
    from src.agent.app.job_worker import serve_job_worker

    serve_job_worker()


def _stream_ttft_inputs(args) -> tuple[tuple[str, ...], str, str]:
    """Questions, model, and route from `--question` / `--model` / `--route` or `--sample`."""
    sample: dict = {}
    if args.sample:
        path = Path(args.sample)
        if not path.is_file():
            raise SystemExit(f"--sample file not found: {path}")
        loaded = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            raise SystemExit(f"--sample {path} must be a JSON object")
        sample = loaded
    if args.question:
        questions = tuple(item.strip() for item in args.question if isinstance(item, str) and item.strip())
    else:
        raw = sample.get("questions", [])
        if not isinstance(raw, list) or not all(isinstance(item, str) for item in raw):
            raise SystemExit("pass --question one or more times, or --sample with a questions list")
        questions = tuple(item.strip() for item in raw if item.strip())
    if not questions:
        raise SystemExit("pass --question one or more times, or --sample with a questions list")
    model_raw = args.model if args.model is not None else sample.get("model", "")
    if not isinstance(model_raw, str) or not model_raw.strip():
        raise SystemExit("pass --model, or --sample with a model name")
    route_raw = args.route if args.route is not None else sample.get("route", "")
    if not isinstance(route_raw, str) or not route_raw.strip():
        raise SystemExit("pass --route, or --sample with a route label")
    return questions, model_raw.strip(), route_raw.strip()


def cmd_stream_ttft(args):
    from evals.stream_ttft import run_stream_ttft

    questions, model, route = _stream_ttft_inputs(args)
    raise SystemExit(
        run_stream_ttft(
            tag=args.tag,
            url=args.url,
            questions=questions,
            model=model,
            route=route,
        )
    )


def cmd_api_bench(args):
    from pathlib import Path

    from src.agent.adapters.llm_litellm import LiteLlm
    from src.agent.app.api_bench import QUESTIONS, default_tag, run_api_bench
    from src.agent.app.config import load_agent_config

    cfg = load_agent_config()
    run_api_bench(
        questions=QUESTIONS,
        llm=LiteLlm(model=cfg.model, api_key=cfg.api_key),
        tag=args.tag or default_tag(),
        runs_dir=Path("evals/runs"),
        results_dir=Path("results"),
        repo_report=Path("REPORT.md"),
        repeat=args.repeat,
    )


def _apply_mcp_url(args) -> None:
    import os

    url = getattr(args, "mcp_url", None)
    if url:
        os.environ["MCP_URL"] = url


def _add_ablation_flags(parser) -> None:
    """Phase-6 ablation switches for agent / agent-eval (wiring only, not core)."""
    parser.add_argument("--no-memory", action="store_true", help="Disable long-term memory")
    parser.add_argument(
        "--fixed-rag",
        action="store_true",
        help="Classic RAG: one search with the raw question; hide search_corpus",
    )
    parser.add_argument("--no-critic", action="store_true", help="Skip the citation critic")
    parser.add_argument(
        "--budget",
        type=int,
        default=1500,
        help="Context token budget (0 = no budget)",
    )


def cmd_agent(args):
    import logging
    import sys

    from src.agent.app.cli import ablation_from_args, agent_ask, agent_repl, confirm_elicit
    from src.agent.app.wiring import build_agent, open_mcp

    if not logging.getLogger().handlers:
        logging.basicConfig(stream=sys.stderr, level=logging.INFO)
    _apply_mcp_url(args)
    mcp = open_mcp(confirm=confirm_elicit)
    try:
        agent = build_agent(mcp=mcp, autonomy=args.autonomy, **ablation_from_args(args))
        try:
            if args.ask:
                code = agent_ask(args.ask, agent=agent)
            else:
                code = agent_repl(agent=agent)
        finally:
            agent.close()
    finally:
        mcp.close()
    raise SystemExit(code)


def cmd_agent_report(args):
    from src.agent_eval.report import main as agent_report

    argv = []
    if args.tag:
        argv.extend(["--tag", args.tag])
    if args.dir:
        argv.extend(["--dir", str(args.dir)])
    if args.out:
        argv.extend(["--out", str(args.out)])
    if args.command:
        argv.extend(["--command", args.command])
    if getattr(args, "compare", None):
        argv.extend(["--compare", args.compare])
    raise SystemExit(agent_report(argv))


def cmd_agent_baseline(args):
    from src.agent_eval.baseline import main as agent_baseline

    argv = ["--from", str(args.from_dir)]
    if args.out:
        argv.extend(["--out", str(args.out)])
    if args.model:
        argv.extend(["--model", args.model])
    if args.predicted_pass_at_1 is not None:
        argv.extend(["--predicted-pass-at-1", str(args.predicted_pass_at_1)])
    raise SystemExit(agent_baseline(argv))


def cmd_agent_eval(args):
    import logging
    import sys
    from datetime import datetime, timezone

    from src.agent.adapters.trace_files import runs_dir, trace_path, write_trace
    from src.agent.app.cli import TASKS, ablation_from_args
    from src.agent.app.wiring import build_agent, open_mcp
    from src.agent_eval.run import run_tasks
    from src.agent_eval.task_schema import load_tasks

    if not logging.getLogger().handlers:
        logging.basicConfig(stream=sys.stderr, level=logging.INFO)
    _apply_mcp_url(args)
    mcp = open_mcp()
    try:
        agent = build_agent(
            mcp=mcp,
            autonomy=getattr(args, "autonomy", "confirm"),
            **ablation_from_args(args),
        )
        try:
            tag = args.tag or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            directory = runs_dir(tag)
            only = [part.strip() for part in args.only.split(",")] if args.only else None

            def write(task_id: str, repeat: int, trace) -> None:
                write_trace(trace_path(directory, task_id, repeat), trace)

            def on_before(task) -> None:
                mcp.set_confirm(lambda _message, t=task: bool(getattr(t, "confirm", False)))

            print(f"run: {directory}")
            code = run_tasks(
                agent.run,
                load_tasks(TASKS),
                repeat=args.repeat,
                write=write,
                available=agent.tool_names,
                only=only,
                resume=getattr(agent, "resume", None),
                on_before=on_before,
                memory=getattr(agent, "memory", None),
                out_dir=directory,
                min_pass=getattr(args, "min_pass", None),
                tag=tag,
            )
        finally:
            agent.close()
    finally:
        mcp.close()
    raise SystemExit(code)


def cmd_catalog_eval(args):
    """Score catalog-search filters. The model row needs OPENROUTER_API_KEY."""
    import asyncio
    import os

    from dotenv import load_dotenv

    from src.agent.app.config import load_agent_config
    from src.agent_eval.catalog_search import run

    load_dotenv(ROOT / ".env")
    sys.stdout.reconfigure(errors="replace")
    cfg = load_agent_config()
    llm = None
    if cfg.api_key:
        from src.agent.adapters.llm_litellm import LiteLlm

        named = os.environ.get("CATALOG_FILTER_MODEL", "").strip()
        if not named or named == "<REPLACE_ME>":
            named = cfg.model
        llm = LiteLlm(model=named, api_key=cfg.api_key, timeout=8)
    raise SystemExit(asyncio.run(run(llm=llm, tag=args.tag)))


def cmd_eval_retrieval(args):
    from src.rag_eval.retrieval_eval import run

    sys.stdout.reconfigure(errors="replace")
    raise SystemExit(run(k=args.k))


def cmd_rag_eval(args):
    from src.rag_eval.run import run

    sys.stdout.reconfigure(errors="replace")
    raise SystemExit(run(repeat=args.repeat, k=args.k))


def cmd_calibrate(args):
    from src.rag_eval.calibrate import calibrate

    sys.stdout.reconfigure(errors="replace")
    path = Path(args.eval) if args.eval else _latest_eval()
    raise SystemExit(calibrate(path))


def cmd_save_baseline(args):
    from src.rag_eval.baseline import metadata_path, write_baseline

    path = Path(args.eval) if args.eval else _latest_eval()
    baseline = write_baseline(path)
    print(f"Baseline: evals/baseline.json from {path.name}")
    print(f"Source metadata: {metadata_path()}")
    print(f"passed every repeat: {len(baseline['passed'])}")
    print(f"flaky: {', '.join(baseline['flaky']) or 'none'}")


def cmd_k_sweep(_args):
    from src.rag_eval.sweep import sweep

    sys.stdout.reconfigure(errors="replace")
    raise SystemExit(sweep())


def cmd_rag_all(_args):
    from src.rag.chunk import chunk_corpus
    from src.rag.config import EMBED_MODEL, INDEX_DIR, PIPELINE_VERSION, ChunkPaths, IngestPaths, IndexPaths
    from src.rag.ingest import ingest, summarize
    from src.rag.pipeline import chunk_current, index_current, index_stamp, run_all
    from src.rag.store import file_sha256, read_json

    sys.stdout.reconfigure(errors="replace")
    ingest_paths, chunk_paths, index_paths = IngestPaths(), ChunkPaths(), IndexPaths()
    stamp_path = INDEX_DIR / "stamp"

    def do_ingest():
        manifest = ingest(paths=ingest_paths)
        print(summarize(manifest))
        if any(file["status"] == "error" for file in manifest["files"].values()):
            raise SystemExit(1)

    def do_chunk():
        summary = chunk_corpus(paths=chunk_paths)
        print(f"{summary['n_chunks']} chunks ({summary['n_boilerplate']} boilerplate, "
              f"{summary['n_ocr']} from OCR pages), max {summary['max_tokens']} tokens")
        if summary["over_cap"]:
            print(f"{len(summary['over_cap'])} chunks are over the cap, for example {summary['over_cap'][:3]}")
            raise SystemExit(1)

    def do_index():
        from src.rag.embed import Embedder
        from src.rag.index import build_index, open_client
        from src.rag.store import read_jsonl

        if not index_paths.chunks.is_file():
            raise SystemExit(f"{index_paths.chunks} not found. Run `python main.py chunk` first.")
        client = open_client(index_paths.index)
        try:
            chunks = read_jsonl(index_paths.chunks)
            n = build_index(chunks, Embedder(cache=index_paths.embedding_cache), client)
        finally:
            client.close()
        stamp_path.write_text(index_stamp(file_sha256(index_paths.chunks), EMBED_MODEL), encoding="utf-8")
        print(f"{n} chunks indexed in {index_paths.index}")

    def chunks_ready() -> bool:
        if not (chunk_paths.chunks.is_file() and chunk_paths.summary.is_file() and ingest_paths.manifest.is_file()):
            return False
        manifest = read_json(ingest_paths.manifest)
        return chunk_current(
            read_json(chunk_paths.summary),
            dataset_version=manifest.get("dataset_version"),
            pipeline_version=PIPELINE_VERSION,
        )

    def index_ready() -> bool:
        saved = stamp_path.read_text(encoding="utf-8") if stamp_path.is_file() else None
        digest = file_sha256(index_paths.chunks) if index_paths.chunks.is_file() else ""
        return index_paths.index.exists() and index_current(saved, digest, EMBED_MODEL)

    def do_retrieval() -> int:
        from src.rag_eval.retrieval_eval import run
        return run()

    def do_answer() -> int:
        from src.rag_eval.run import run
        return run()

    raise SystemExit(run_all(
        ingest=do_ingest, chunk=do_chunk, index=do_index, retrieval=do_retrieval, answer=do_answer,
        chunk_current=chunks_ready, index_current=index_ready,
    ))


def cmd_aggregate_reports(_args):
    from src.rag.config import OUTPUT_DIR, ROOT
    from src.rag_eval.aggregate import format_runs, load_reports, splice

    report = ROOT / "RAG_REPORT.md"
    text = report.read_text(encoding="utf-8") if report.exists() else "# RAG report\n"
    report.write_text(splice(text, format_runs(load_reports(OUTPUT_DIR))), encoding="utf-8")
    print(f"Report: {report}")


def _latest_eval() -> Path:
    from src.rag.config import OUTPUT_DIR

    found = sorted(OUTPUT_DIR.glob("eval-v*.json"))
    if not found:
        raise SystemExit(f"No eval-v*.json in {OUTPUT_DIR}. Pass --eval.")
    return found[-1]


def cmd_search(args):
    from src.rag.config import IndexPaths
    from src.rag.index import Filters
    from src.rag.retrieve import load_retriever

    paths = IndexPaths()
    if not paths.index.exists():
        raise SystemExit(f"{paths.index} not found. Run `python main.py index` first.")
    sys.stdout.reconfigure(errors="replace")           # chunk text may hold characters the console cannot show
    filters = Filters(doc_types=tuple(args.doc_type) if args.doc_type else None, as_of_min=args.as_of_min,
                      include_boilerplate=args.include_boilerplate, include_skip=args.include_skip)
    hits = load_retriever(paths, log=print).search(args.query, args.config, filters=filters, k=args.k)
    if not hits:
        print("No hits.")
    for rank, hit in enumerate(hits, start=1):
        c = hit.chunk
        where = f"{c['source']} p.{c['page_start']}" + (f"-{c['page_end']}" if c["page_end"] != c["page_start"] else "")
        print(f"{rank}. {hit.score:.4f}  {dict(hit.ranks)}  {c['chunk_id']}")
        print(f"   {where} | {c['section']} | {c['doc_type']} | as_of {c['as_of']}")
        print(f"   {' '.join(c['text'].split())[:240]}")


RAG_STUBS = {}


def cmd_rag_stub(args):
    phase, what = RAG_STUBS[args.cmd]
    print(f"`{args.cmd}` is not implemented yet. It lands in Phase {phase} of tasks/hw02-plan.md: {what}.")
    raise SystemExit(2)


def _add_rag_stubs(sub):
    for name, (phase, what) in RAG_STUBS.items():
        p = sub.add_parser(name, help=f"[RAG, phase {phase}, not implemented] {what}")
        p.set_defaults(fn=cmd_rag_stub)


def main():
    parser = argparse.ArgumentParser(description="Structured extraction service and RAG pipeline")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("extract", help="Extract and cache text from all PDFs").set_defaults(fn=cmd_extract)

    p = sub.add_parser("run", help="Run extraction with a config, then score it")
    p.add_argument("--config", required=True)
    p.add_argument("--golden", action="store_true", help="Only the golden-set documents")
    p.add_argument("--limit", type=int, help="Only the first N documents")
    p.add_argument("--golden-version", default="v1", help="Golden set version: v1 = golden.json, vN = golden_vN.json")
    p.add_argument("--input", choices=["text", "pdf"], help="Override input_mode from the config")
    p.add_argument("--prompt", help="Prompt version override, e.g. v2 or latest")
    p.set_defaults(fn=cmd_run)

    p = sub.add_parser("eval", help="Score a run against the golden set and write its report")
    p.add_argument("run_dir")
    p.add_argument("--golden-version", default="v1", help="Golden set version: v1 = golden.json, vN = golden_vN.json")
    p.set_defaults(fn=cmd_eval)

    p = sub.add_parser("grid", help="Run several configs (and prompt versions) on the golden set")
    p.add_argument("--configs", nargs="+", help="Config files; default is every file in configs/")
    p.add_argument("--prompts", nargs="+", help="Prompt versions to run for each config, e.g. v1 v2")
    p.add_argument("--all", action="store_true", help="Run on all documents instead of the golden set")
    p.add_argument("--limit", type=int, help="Only the first N documents")
    p.add_argument("--golden-version", default="v1", help="Golden set version: v1 = golden.json, vN = golden_vN.json")
    p.add_argument("--input", choices=["text", "pdf"], help="Override input_mode from each config")
    p.set_defaults(fn=cmd_grid)

    p = sub.add_parser("report", help="Aggregate all scored runs into REPORT.md")
    p.add_argument("--all", action="store_true", required=True, help="Include every run in results/")
    p.set_defaults(fn=cmd_report)

    p = sub.add_parser("ingest", help="[RAG] Extract PDFs and HTML to Markdown in data/md/ (normalize, dedup, split versions)")
    p.add_argument("--full", action="store_true", help="Ignore the extraction cache and re-extract every file")
    p.add_argument("--workers", type=int, default=1, help="Parallel extraction processes")
    p.add_argument("--only", nargs="+", help="Trial run: only catalog files whose path contains one of these texts")
    p.add_argument(
        "--sources",
        help="Comma-separated data roots (each with doc_meta.yaml), e.g. data,data/poisoned; requires --out",
    )
    p.add_argument("--out", help="Write md/, manifest.json, manifests/ and audit/ here instead of data/")
    p.set_defaults(fn=cmd_ingest)

    p = sub.add_parser("ocr", help="[RAG] OCR the pages ingest marked ocr_required (needs requirements-ocr.txt)")
    p.add_argument("--only", nargs="+", help="Only files whose path contains one of these texts")
    p.add_argument("--limit", type=int, help="Stop after this many pages (trial run)")
    p.set_defaults(fn=cmd_ocr)

    p = sub.add_parser("chunk", help="[RAG] Chunk data/md/ by heading into data/chunks.jsonl")
    p.add_argument("--only", nargs="+", help="Trial run: only documents whose id contains one of these texts")
    p.add_argument("--md", help="Read Markdown from this directory instead of data/md/")
    p.add_argument("--out", help="Write chunks.jsonl and chunks_manifest.json here instead of data/")
    p.set_defaults(fn=cmd_chunk)

    p = sub.add_parser("chunk-compare", help="[RAG] Compare heading-aware chunks with fixed windows")
    p.add_argument("--config", help="YAML of documents to compare (default measurements/chunking/targets.yaml)")
    p.set_defaults(fn=cmd_chunk_compare)

    p = sub.add_parser("index", help="[RAG] Embed data/chunks.jsonl into the Qdrant index (index/)")
    p.add_argument("--chunks", help="Read chunks.jsonl from this path instead of data/chunks.jsonl")
    p.add_argument("--index", help="Write the Qdrant index directory here instead of index/")
    p.set_defaults(fn=cmd_index)

    p = sub.add_parser("search", help="[RAG] Search the index and print the top hits")
    p.add_argument("query")
    p.add_argument("--config", choices=["vector", "bm25", "hybrid", "rerank"], default="hybrid")
    p.add_argument("-k", type=int, default=5, help="Hits to print")
    p.add_argument("--doc-type", nargs="+", help="Only these document types, e.g. listing single_asset_om")
    p.add_argument("--as-of-min", help="Only documents dated on or after this, e.g. 2024 or 2024-06")
    p.add_argument("--include-boilerplate", action="store_true", help="Also search disclaimers and tables of contents")
    p.add_argument("--include-skip", action="store_true", help="Also search sale / rent comparables")
    p.set_defaults(fn=cmd_search)

    p = sub.add_parser("ask", help="[RAG] Answer a question from the index, with citations")
    p.add_argument("question")
    p.add_argument("--config", choices=["vector", "bm25", "hybrid", "rerank"], default="rerank")
    p.add_argument("-k", type=int, default=5, help="Chunks retrieved before packing the context")
    p.add_argument("--doc-type", nargs="+", help="Only these document types, e.g. listing single_asset_om")
    p.add_argument("--as-of-min", help="Only documents dated on or after this, e.g. 2024 or 2024-06")
    p.add_argument("--include-boilerplate", action="store_true")
    p.add_argument("--include-skip", action="store_true", help="Also use sale / rent comparables")
    p.add_argument("--log", help="Append the JSONL record here (default output/answers-<timestamp>.jsonl)")
    p.set_defaults(fn=cmd_ask)

    sub.add_parser("lint-testset", help="[RAG] Check evals/testset.json against data/chunks.jsonl").set_defaults(
        fn=cmd_lint_testset)

    sub.add_parser("agent-lint", help="Check evals/agent_tasks.json for chunk ids, leaked answers, and tool names").set_defaults(
        fn=cmd_agent_lint)

    p = sub.add_parser(
        "mcp-server",
        help="Run the corpus MCP server (stdio by default; --http for shared streamable-HTTP)",
    )
    p.add_argument("--http", action="store_true", help="Serve streamable-HTTP (one process, many clients)")
    p.add_argument("--host", default=None, help="HTTP bind host (default 127.0.0.1 / CORPUS_MCP_HOST)")
    p.add_argument("--port", type=int, default=None, help="HTTP bind port (default 8000 / CORPUS_MCP_PORT)")
    p.set_defaults(fn=cmd_mcp_server)

    p = sub.add_parser("trace", help="Pretty-print a gateway request log entry")
    p.add_argument("--last", action="store_true", help="Print the newest log_<UTC timestamp>.json entry")
    p.set_defaults(fn=cmd_trace)

    p = sub.add_parser("api", help="Run the HTTP gateway")
    p.add_argument("--host", default="127.0.0.1", help="Bind host")
    p.add_argument("--port", type=int, default=8000, help="Bind port")
    p.set_defaults(fn=cmd_api)

    sub.add_parser("job-worker", help="Run the durable job worker (arq)").set_defaults(fn=cmd_job_worker)

    p = sub.add_parser("api-bench", help="Bench POST /ask with the response cache off, then on")
    p.add_argument("--tag", default=None, help="Run tag (default api-bench-<UTC timestamp>)")
    p.add_argument("--repeat", type=int, default=1, help="Run the question set this many times per cache mode")
    p.set_defaults(fn=cmd_api_bench)

    p = sub.add_parser(
        "stream-ttft",
        help="Time live POST /ask/stream (client TTFT, first tool_start, logged model first-delta)",
    )
    p.add_argument("--tag", default="hw04-stream-ttft", help="Folder under evals/runs and results")
    p.add_argument("--url", default="http://127.0.0.1:8000", help="Running gateway base URL")
    p.add_argument(
        "--sample",
        default=None,
        help="JSON file with questions, model, and route. Published sample: tests/agent/stream_ttft_sample.json",
    )
    p.add_argument(
        "--question",
        action="append",
        default=None,
        help="Question to time. Repeat for another. Used instead of questions in --sample",
    )
    p.add_argument("--model", default=None, help="Model name written on the report. Required if --sample has none")
    p.add_argument("--route", default=None, help="Route label written on the report. Required if --sample has none")
    p.set_defaults(fn=cmd_stream_ttft)

    p = sub.add_parser(
        "agent",
        help="Ask one question with the tool-calling agent",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument(
        "--ask",
        default=None,
        help="One user question (omit for an interactive REPL with /up /down /quit)",
    )
    p.add_argument(
        "--autonomy",
        default="confirm",
        choices=["read_only", "confirm", "auto"],
        help="read_only drops side effects, confirm asks, auto does not ask",
    )
    p.add_argument("--mcp-url", default=None, help="Shared corpus MCP URL (sets MCP_URL; else stdio spawn)")
    _add_ablation_flags(p)
    p.set_defaults(fn=cmd_agent)

    p = sub.add_parser(
        "agent-eval",
        help="Run agent tasks and write traces under evals/runs",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--only", help="Comma-separated task ids or kinds, for example a09 or no_tool")
    p.add_argument("--mcp-url", default=None, help="Shared corpus MCP URL (sets MCP_URL; else stdio spawn)")
    p.add_argument(
        "--autonomy",
        default="confirm",
        choices=["read_only", "confirm", "auto"],
        help="read_only drops side effects, confirm asks, auto does not ask",
    )
    p.add_argument("--repeat", type=int, default=1, help="How many times to run each selected task")
    p.add_argument("--tag", help="Folder name under evals/runs (default: UTC timestamp)")
    p.add_argument(
        "--min-pass",
        type=float,
        default=None,
        help="Exit 1 when overall pass rate is below this value",
    )
    _add_ablation_flags(p)
    p.set_defaults(fn=cmd_agent_eval)

    p = sub.add_parser(
        "catalog-eval",
        help="Score catalog search filters for the keyword parser and the filter model",
    )
    p.add_argument("--tag", help="Folder name under evals/runs (default: UTC timestamp)")
    p.set_defaults(fn=cmd_catalog_eval)

    p = sub.add_parser(
        "agent-report",
        help=(
            "Deterministic REPORT.md from evals/runs/<tag> "
            "(writes evals/runs/<tag>/REPORT.md and results/<tag>/REPORT.md)"
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--tag", help="evals/runs/<tag> name")
    p.add_argument("--dir", help="run directory (overrides --tag path)")
    p.add_argument(
        "--out",
        help="write only this REPORT.md path (skip dual default paths)",
    )
    p.add_argument(
        "--command",
        help="if set, write summary.json with this command string before rendering",
    )
    p.add_argument(
        "--compare",
        help="other run tag to compare via summary.json (default: first↔final when both exist)",
    )
    p.set_defaults(fn=cmd_agent_report)

    p = sub.add_parser(
        "agent-baseline",
        help=(
            "Write evals/agent-eval.baseline.json from an explicit run dir "
            "(requires --from; does not auto-pick a run)"
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument(
        "--from",
        dest="from_dir",
        required=True,
        help="run directory containing summary.json (e.g. evals/runs/first)",
    )
    p.add_argument(
        "--out",
        default="evals/agent-eval.baseline.json",
        help="output JSON path",
    )
    p.add_argument("--model", default=None, help="optional model id to record")
    p.add_argument(
        "--predicted-pass-at-1",
        dest="predicted_pass_at_1",
        type=float,
        default=None,
        help="optional predicted pass@1 to record",
    )
    p.set_defaults(fn=cmd_agent_baseline)

    p = sub.add_parser("eval-retrieval", help="[RAG] recall@k and MRR for each search config on the answerable test cases")
    p.add_argument("-k", type=int, default=5, help="Chunks retrieved per question")
    p.set_defaults(fn=cmd_eval_retrieval)

    p = sub.add_parser("rag-eval", help="[RAG] Answer the test set, score it, run the judge, check the gate")
    p.add_argument("--repeat", type=int, default=1, help="Answer the set this many times")
    p.add_argument("-k", type=int, default=5, help="Chunks retrieved per question")
    p.set_defaults(fn=cmd_rag_eval)

    p = sub.add_parser("calibrate", help="[RAG] Compare the judge with evals/labels.json on a saved eval")
    p.add_argument("--eval", help="Eval JSON the labels were written against (default: newest output/eval-v*.json)")
    p.set_defaults(fn=cmd_calibrate)

    p = sub.add_parser("save-baseline", help="[RAG] Write evals/baseline.json and evals/baseline.source-metadata.json from a repeated rag-eval JSON")
    p.add_argument("--eval", help="Eval JSON from rag-eval --repeat 3 (default: newest output/eval-v*.json)")
    p.set_defaults(fn=cmd_save_baseline)

    sub.add_parser("k-sweep", help="[RAG] Answer the test set at k=3, 5 and 10 and write RAG_REPORT.md").set_defaults(
        fn=cmd_k_sweep)
    sub.add_parser("aggregate-reports", help="[RAG] Add every output/report-v*.md row to RAG_REPORT.md").set_defaults(
        fn=cmd_aggregate_reports)
    sub.add_parser("rag-all", help="[RAG] Ingest, chunk, index, retrieval eval, and answer eval. Skips OCR and unchanged inputs").set_defaults(
        fn=cmd_rag_all)

    _add_rag_stubs(sub)

    args = parser.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
