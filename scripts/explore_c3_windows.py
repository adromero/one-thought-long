"""Exploratory (not preregistered): C3's statistic by generation window, to separate a fixed
model style (present at generation 0) from history (growing with generations).

    uv run python scripts/explore_c3_windows.py      # from the repo root; needs runs/main3c.db, runs/main2.db
"""
import itertools, sqlite3, statistics as st, sys, random
sys.path.insert(0, ".")
from civ.metrics.hypotheses3c import texts_of, _cos
from civ.metrics.embed import Embedder
from civ.runs import retired_chains
c3 = sqlite3.connect("file:runs/main3c.db?mode=ro", uri=True)
c2 = sqlite3.connect("file:runs/main2.db?mode=ro", uri=True)
emb = Embedder("nomic-embed-text")
gone = retired_chains(c2, "main2-43004d370a")
def vectors(t):
    keys = sorted(t); return dict(zip(keys, emb([t[k] for k in keys])))
windows = {"g0": [0], "g1-4": range(1, 5), "g5-9": range(5, 10), "g10-19": range(10, 20), "g20-39": range(20, 40)}
for k in (2, 8):
    vx = {("codex", c, g): v for (c, g), v in vectors(texts_of(c3, "main3c-00cdacc8c1", "A", k)).items()}
    vc = {("claude", c, g): v for (c, g), v in vectors(texts_of(c2, "main2-43004d370a", "A", k)).items() if c not in gone}
    vec = vx | vc
    gx = sorted({(m, c) for m, c, _ in vx}); gc = sorted({(m, c) for m, c, _ in vc})
    for name, gens in windows.items():
        def pd(x, y):
            ds = [_cos(vec[(*x, g)], vec[(*y, g)]) for g in gens if (*x, g) in vec and (*y, g) in vec]
            return st.fmean(ds) if ds else None
        wx = st.fmean(d for x, y in itertools.combinations(gx, 2) if (d := pd(x, y)) is not None)
        wc = st.fmean(d for x, y in itertools.combinations(gc, 2) if (d := pd(x, y)) is not None)
        bt = st.fmean(d for x in gx for y in gc if (d := pd(x, y)) is not None)
        print(f"k={k} {name:7s} within-codex {wx:.3f} within-claude {wc:.3f} between {bt:.3f} between-within_codex {bt-wx:+.3f}")
