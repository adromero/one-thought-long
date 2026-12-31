"""Exploratory (not preregistered): is Codex's mid-run stop and late recovery tied to the generation?

Runs 3C and 4c gave Codex the same words at every generation (run 2's draw). For each generation at
k = 8 (and k = 2 in run 3C): how many A chains' lives changed the file, the words, and how full the files
were when the lives began. If the two runs move together generation by generation, something about the
generation (its words, or a shared fill schedule) drives the stop, not chance.

    uv run python scripts/explore_codex_generations.py
"""
import collections
import json
import sqlite3
import statistics as st

RUNS = {"3C k=8": ("runs/main3c.db", "main3c-00cdacc8c1", 8), "4c k=8": ("runs/main4c.db", "main4c-afb253810b", 8),
        "3C k=2": ("runs/main3c.db", "main3c-00cdacc8c1", 2),
        "Claude 4a k=8": ("runs/main4a.db", "main4a-e1ece90509", 8)}


def per_generation(db, run, k):
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    acc = collections.Counter(l for (l,) in c.execute("SELECT life FROM ops WHERE accepted=1 AND actor='life'"))
    wrote, words, fill = collections.Counter(), {}, collections.defaultdict(list)
    for lid, g, w, prompt in c.execute("SELECT l.id, l.generation, l.words, l.prompt FROM lives l JOIN chains ch ON "
                                       "ch.id=l.chain WHERE l.run=? AND ch.condition='A' AND ch.k=? AND l.status='done'",
                                       (run, k)):
        wrote[g] += acc[lid] > 0
        words[g] = json.loads(w)
        fill[g].append(len(prompt.encode()))
    return wrote, words, {g: st.median(v) for g, v in fill.items()}


def corr(xs, ys):
    mx, my = st.fmean(xs), st.fmean(ys)
    sx = sum((x - mx) ** 2 for x in xs) ** 0.5
    sy = sum((y - my) ** 2 for y in ys) ** 0.5
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (sx * sy) if sx and sy else float("nan")


data = {name: per_generation(*args) for name, args in RUNS.items()}
print("gen  " + "  ".join(f"{n:>13s}" for n in RUNS) + "   prompt bytes (3C k=8)   words")
for g in range(40):
    print(f"{g:3d}  " + "  ".join(f"{data[n][0][g]:>13d}" for n in RUNS) + f"   {data['3C k=8'][2][g]:>8.0f}   " + ", ".join(data["3C k=8"][1][g]))
late = range(15, 40)
for a, b in (("3C k=8", "4c k=8"), ("3C k=8", "3C k=2"), ("3C k=8", "Claude 4a k=8"), ("4c k=8", "Claude 4a k=8")):
    print(f"correlation over generations 15-39, {a} vs {b}: {corr([data[a][0][g] for g in late], [data[b][0][g] for g in late]):.2f}")
