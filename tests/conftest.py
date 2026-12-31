import json

import pytest

from civ.config import ROOT, load_config
from civ.db import connect, dumps, transaction


@pytest.fixture
def config():
    return load_config(ROOT / "configs" / "toy.yaml")


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "t.db")
    yield c
    c.close()


@pytest.fixture
def life(conn, config):
    """A run, one chain with a 120-byte limit, and one running life."""
    with transaction(conn):
        conn.execute("INSERT INTO runs(id, kind, config_hash, words_hash, config_json, started, status) "
                     "VALUES('r','toy','h','w',?, 'now','running')", (json.dumps(config),))
        conn.execute("INSERT INTO chains(id, run, condition, arm, toolset, k, size_limit, chain_index, seed) "
                     "VALUES(1,'r','A','notask','full',1,120,0,1)")
        conn.execute("INSERT INTO lives(id, run, chain, generation, words, prompt, system_prompt, status, "
                     "started) VALUES(1,'r',1,0,?,'','','running','now')", (dumps(["a", "b", "c", "d"]),))
    return 1
