"""Server config read once from env."""

import dataclasses
from pathlib import Path

import pytest

from src.corpus_mcp.config import Config


def test_defaults_when_env_is_empty():
    assert Config.from_env({}) == Config(backend="index", index_dir=None, allowed_doc_types=None)


def test_reads_index_dir_and_allow_list():
    cfg = Config.from_env({"CORPUS_INDEX_DIR": "index_hw03", "ALLOWED_DOC_TYPES": " listing, other ,"})
    assert cfg.index_dir == Path("index_hw03")
    assert cfg.allowed_doc_types == ("listing", "other")


@pytest.mark.parametrize("value", ["", " , "])
def test_empty_allow_list_means_every_kind(value):
    assert Config.from_env({"ALLOWED_DOC_TYPES": value}).allowed_doc_types is None


def test_empty_index_value_means_default():
    assert Config.from_env({"CORPUS_INDEX_DIR": ""}).index_dir is None


def test_config_is_frozen():
    with pytest.raises(dataclasses.FrozenInstanceError):
        Config.from_env({}).backend = "fake"  # type: ignore[misc]
