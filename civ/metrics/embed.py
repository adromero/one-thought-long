"""Text embeddings from a local Ollama (this machine), cached per model under runs/.
Used by the run-3L analysis; the same models and prefixes as scripts/novelty_checks.py."""
from __future__ import annotations

import hashlib
import json
import math
import pickle
import urllib.request

from civ.config import ROOT

URL = "http://127.0.0.1:11434/api/embed"
PREFIX = {"nomic-embed-text": "clustering: ", "mxbai-embed-large": "", "embeddinggemma": "task: clustering | query: "}
CONTEXT = {"nomic-embed-text": 2048, "mxbai-embed-large": 512, "embeddinggemma": 2048}


def unit(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


class Embedder:
    def __init__(self, model: str = "nomic-embed-text"):
        self.model = model
        self.path = ROOT / "runs" / f"embed-cache-{model}.pkl"
        self.cache: dict[str, list[float]] = pickle.loads(self.path.read_bytes()) if self.path.exists() else {}

    def __call__(self, texts: list[str]) -> list[list[float]]:
        keys = [hashlib.sha1(t.encode()).hexdigest() for t in texts]
        todo = [(k, t) for k, t in dict(zip(keys, texts)).items() if k not in self.cache]
        for i in range(0, len(todo), 64):
            batch = todo[i:i + 64]
            body = json.dumps({"model": self.model, "input": [PREFIX[self.model] + t for _, t in batch],
                               "options": {"num_ctx": CONTEXT[self.model]}, "truncate": True}).encode()
            req = urllib.request.Request(URL, body, {"Content-Type": "application/json"})
            for (k, _), e in zip(batch, json.load(urllib.request.urlopen(req, timeout=600))["embeddings"]):
                self.cache[k] = unit(e)
        if todo:
            self.path.write_bytes(pickle.dumps(self.cache))
        return [self.cache[k] for k in keys]
