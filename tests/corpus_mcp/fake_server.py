"""Test entry: the real `serve` over a fake backend. Run as `python -m tests.corpus_mcp.fake_server`."""

from src.contracts.search_hit import SearchHit
from src.corpus_mcp.config import Config
from src.corpus_mcp.server import serve


class FakeBackend:
    """One fixed hit. Lets the stdio test run without an index."""

    def search(self, query, k, *, doc_types, as_of_min):
        return [SearchHit(chunk_id="fake#0", source="fake.pdf", section="S", as_of="2024-01-01", text=query)]


if __name__ == "__main__":
    import os

    env_config = Config.from_env(os.environ)
    enable_write = (os.environ.get("ENABLE_WRITE_TOOLS", "") or "").strip() == "1"
    serve(
        Config(
            "fake",
            None,
            env_config.allowed_doc_types,
            transport=env_config.transport,
            host=env_config.host,
            port=env_config.port,
        ),
        FakeBackend(),
        enable_write_tools=enable_write,
    )
