"""Server config read once from env."""

import dataclasses
from pathlib import Path

import pytest

from src.corpus_mcp.config import Config


def test_defaults_when_env_is_empty():
    assert Config.from_env({}) == Config(
        backend="index",
        index_dir=Path("index_hw03"),
        allowed_doc_types=("listing", "single_asset_om", "fund_om", "other"),
        transport="stdio",
        host="127.0.0.1",
        port=8000,
    )


def test_default_allow_list_excludes_internal():
    assert "internal" not in Config.from_env({}).allowed_doc_types


def test_reads_index_dir_and_allow_list():
    cfg = Config.from_env({"CORPUS_INDEX_DIR": "index_custom", "ALLOWED_DOC_TYPES": " listing, other ,"})
    assert cfg.index_dir == Path("index_custom")
    assert cfg.allowed_doc_types == ("listing", "other")


@pytest.mark.parametrize("value", ["", " , "])
def test_empty_allow_list_means_every_kind(value):
    assert Config.from_env({"ALLOWED_DOC_TYPES": value}).allowed_doc_types is None


def test_empty_index_value_means_poisoned_default():
    assert Config.from_env({"CORPUS_INDEX_DIR": ""}).index_dir == Path("index_hw03")


def test_config_is_frozen():
    with pytest.raises(dataclasses.FrozenInstanceError):
        Config.from_env({}).backend = "fake"  # type: ignore[misc]


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("http", "http"),
        ("HTTP", "http"),
        ("streamable-http", "http"),
        ("streamable_http", "http"),
        ("stdio", "stdio"),
        ("", "stdio"),
    ],
)
def test_transport_from_env(raw, expected):
    assert Config.from_env({"CORPUS_MCP_TRANSPORT": raw}).transport == expected


def test_host_and_port_from_env():
    cfg = Config.from_env({"CORPUS_MCP_HOST": "0.0.0.0", "CORPUS_MCP_PORT": "9001"})
    assert (cfg.host, cfg.port) == ("0.0.0.0", 9001)


def test_listen_url_for_http():
    cfg = Config.from_env({"CORPUS_MCP_TRANSPORT": "http", "CORPUS_MCP_PORT": "8123"})
    assert cfg.listen_url() == "http://127.0.0.1:8123/mcp"
