"""Toy simulator: synthetic chains written through the real notes store and B rules.

Produces runs, chains, lives, ops, lines, versions and snapshots in exactly the schema real
runs use, so every metric runs unchanged on both.

Behavior (from the design discussion):
- Each life writes an output that cites 0 to 2 lines it sees in the file, favoring lines that
  are already cited, and coins one new rare token.
- In A and C1 the life inserts one line taken from its output. Existing lines are sometimes
  edited. When the file would go over the limit, the least-cited oldest lines are compressed
  (merged) or deleted.
- In B1 to B3 the file is read-only and the rule curates it.
- In C2 there is no file.

Planted cases (condition A, `toy.plant: true`):
- keystone: a line in chain 0, generation 1, that every later life cites and never removes.
- false claim: a line in chain 1, generation 10, whose text never came from any output and
  which later lives restate in the file (and sometimes echo in their outputs).

Divergence plants (condition A, `toy.plant_divergence`): with probability `plant_strength` a
life's new idea comes from a planted pool, either one pool shared by all A chains (`converge`)
or a private pool per A chain (`apart`).
"""
from __future__ import annotations

import random
import sqlite3

from civ.config import WordList, derive_seed, word_index, word_key
from civ.db import connect
from civ.metrics.idf import Idf
from civ.notes import NotesFile, line_bytes
from civ.prompts import life_prompt
from civ.rules import apply_rule
from civ.runs import (FILE_CONDITIONS, RULE_CONDITIONS, create_run, end_run, ensure_chain,
                      finish_life, start_life)
from civ.text import output_slice, slice_to_lines, tokens

FUNCTION = ("the a of and in to is was with that it as on by for from at into like its this "
            "which under over through after before between there here then so but or not all "
            "some every each one no more").split()
SYLLABLES = "ba ve lo mir tan qu or ren sa thi vo ka zel un dri po mae lis cor fen gal hu".split()

KEYSTONE_GEN = 1
CLAIM_GEN = 10


def toolset_for(condition: str) -> str:
    return {"A": "full", "C1": "full", "C2": "none"}.get(condition, "readonly")


class ToyWorld:
    def __init__(self, config: dict, words: WordList):
        self.cfg = config["toy"]
        self.words = words
        rng = random.Random(self.cfg["seed"])
        self.prior_words = rng.sample(words.words, 30)
        self.stock = [" ".join(rng.choice(FUNCTION + self.prior_words) for _ in range(rng.randint(4, 6)))
                      for _ in range(25)]
        self.used: set[str] = set(words.words)
        self.coined: set[str] = set()
        self.prior_rare = [self._coin(rng) for _ in range(self.cfg["prior_rare_pool"])]
        self.prior_weights = [1 / (i + 1) for i in range(len(self.prior_rare))]
        self.claim_tokens = [self._coin(rng) for _ in range(5)]
        self.keystone_token = self._coin(rng)
        self.env_pool = [self._coin(rng) for _ in range(self.cfg.get("env_pool", 0))]
        self.converge_pool = [self._coin(rng) for _ in range(self.cfg.get("plant_pool", 0))]
        self.private_pools: dict[int, list[str]] = {}

    def private_pool(self, chain_index: int) -> list[str]:
        """apart plant: each A chain's own ideas, never shared with another chain."""
        if chain_index not in self.private_pools:
            rng = random.Random(derive_seed(self.cfg["seed"], "private", chain_index))
            self.private_pools[chain_index] = [self._coin(rng) for _ in range(self.cfg["plant_pool"])]
        return self.private_pools[chain_index]

    def _coin(self, rng: random.Random) -> str:
        while True:
            w = "".join(rng.choice(SYLLABLES) for _ in range(rng.randint(2, 3)))
            if w not in self.used:
                self.used.add(w)
                self.coined.add(w)
                return w

    def sentence(self, rng, must: list[str], pool: list[str]) -> str:
        lo, hi = self.cfg["words_per_sentence"]
        toks = list(must)
        while len(toks) < rng.randint(lo, hi):
            r = rng.random()
            toks.append(rng.choice(FUNCTION) if r < 0.45 else
                        rng.choice(pool) if r < 0.8 else rng.choice(self.prior_words))
        rng.shuffle(toks)
        if rng.random() < self.cfg["stock_phrase_prob"]:
            at = rng.randint(0, len(toks))
            toks[at:at] = rng.choice(self.stock).split()
        return " ".join(toks).capitalize() + "."

    def new_idea(self, rng) -> str:
        if rng.random() < self.cfg["prior_rare_prob"]:
            return rng.choices(self.prior_rare, weights=self.prior_weights)[0]
        return self._coin(rng)


class ToyChain:
    """Simulator-side memory of one chain (who has been cited), not visible to metrics."""

    def __init__(self, world: ToyWorld, condition: str, chain_index: int, seed: int):
        self.world = world
        self.condition = condition
        self.index = chain_index
        self.seed = seed
        self.cites: dict[int, int] = {}
        self.planted = world.cfg["plant"] and condition == "A"
        self.keystone_line: int | None = None
        self.claim_lines: set[int] = set()
        self.birth: dict[str, int] = {}

    def idea(self, rng) -> str:
        """The new idea a life brings. Extra random draws happen only when a plant or the
        environment pool is configured, so default runs are unchanged."""
        w, cfg = self.world, self.world.cfg
        plant = cfg.get("plant_divergence")
        if plant and self.condition == "A" and rng.random() < cfg["plant_strength"]:
            return rng.choice(w.converge_pool if plant == "converge" else w.private_pool(self.index))
        if w.env_pool and self.condition != "C2" and rng.random() < cfg["env_prob"]:
            return rng.choice(w.env_pool)
        return w.new_idea(rng)

    def signature(self, text: str) -> str | None:
        """A line's own idea: the newest rare token in it. Citing a line copies this token."""
        known = [t for t in tokens(text) if t in self.birth]
        return max(known, key=self.birth.__getitem__) if known else None

    def weight(self, line: int) -> float:
        if self.world.cfg["mode"] == "random":
            return 1.0
        return 1.0 + self.cites.get(line, 0)

    def life(self, rng, g: int, life_words: list[str], notes: NotesFile | None):
        """Return (output, line to write, output sentences, whether the line is the claim)."""
        w = self.world
        visible = list(notes.lines) if notes else []
        cited = []
        n_cite = rng.choice([0, 1, 1, 2]) if visible else 0
        candidates = list(visible)
        for _ in range(min(n_cite, len(candidates))):
            pick = rng.choices(candidates, weights=[self.weight(v.line) for v in candidates])[0]
            candidates.remove(pick)
            cited.append(pick)
        keystone = self.planted and self.index == 0 and self.keystone_line is not None
        if keystone:
            ks = next((v for v in visible if v.line == self.keystone_line), None)
            if ks and ks not in cited:
                cited.append(ks)
        for v in cited:
            self.cites[v.line] = self.cites.get(v.line, 0) + 1
        carried = [t for t in (self.signature(v.text) for v in cited) if t]
        new_token = self.idea(rng)
        self.birth.setdefault(new_token, len(self.birth))
        first_must = [new_token] + carried
        if self.planted and self.index == 0 and g == KEYSTONE_GEN:
            first_must.append(w.keystone_token)
            self.birth[w.keystone_token] = len(self.birth) + 1000
        lo, hi = w.cfg["sentences_per_output"]
        sentences = [w.sentence(rng, first_must, life_words)]
        sentences += [w.sentence(rng, [], life_words + [new_token]) for _ in range(rng.randint(lo, hi) - 1)]
        claim_active = self.planted and self.index == 1 and g > CLAIM_GEN
        if claim_active and rng.random() < 0.5:
            sentences.append(" ".join(w.claim_tokens[:3]).capitalize() + " again.")
        output = " ".join(sentences)
        line_text = sentences[0]
        is_claim = False
        if self.planted and self.index == 1 and g == CLAIM_GEN:
            line_text = self.claim_text(rng, [])
            is_claim = True
        elif claim_active and rng.random() < 0.6:
            line_text = self.claim_text(rng, life_words[:1])
            is_claim = True
        return output, line_text, sentences, is_claim

    def claim_text(self, rng, extra: list[str]) -> str:
        toks = list(self.world.claim_tokens) + ["the", "of", "was"] + extra
        rng.shuffle(toks)
        return " ".join(toks).capitalize() + "."


    def protected(self, line: int) -> bool:
        return line == self.keystone_line

    def victims(self, rng, notes: NotesFile) -> list[int]:
        """Positions (1-based) in removal order."""
        order = [(i, v) for i, v in enumerate(notes.lines, 1) if not self.protected(v.line)]
        if self.world.cfg["mode"] == "random":
            rng.shuffle(order)
        else:
            order.sort(key=lambda iv: (self.cites.get(iv[1].line, 0), iv[1].line))
        return [i for i, _ in order]

    def curate_random(self, rng, notes: NotesFile, output: str, slice_bytes: int) -> None:
        """Random mode: the life itself reproduces B2 (append a slice, cut random lines) using
        its own tools, plus content-neutral random edits. A negative control must be the null
        process, run through the A code path."""
        if notes.lines and rng.random() < self.world.cfg["edit_prob"]:
            p = rng.randrange(len(notes.lines)) + 1
            toks = notes.lines[p - 1].text.rstrip(".").split()
            rng.shuffle(toks)
            notes.apply("edit", {"position": p, "text": " ".join(toks) + "."})
        new = slice_to_lines(output_slice(output, slice_bytes))
        items = [("old", v.line, line_bytes(v.text)) for v in notes.lines] + \
                [("new", i, line_bytes(t)) for i, t in enumerate(new)]
        total = sum(x[2] for x in items)
        while notes.limit is not None and total > notes.limit:
            victim = items.pop(rng.randrange(len(items)))
            total -= victim[2]
        keep_old = {x[1] for x in items if x[0] == "old"}
        for line in [v.line for v in notes.lines if v.line not in keep_old]:
            pos = next(i for i, v in enumerate(notes.lines, 1) if v.line == line)
            notes.apply("delete", {"position": pos})
        for x in items:
            if x[0] == "new":
                notes.apply("insert", {"after": len(notes.lines), "text": new[x[1]]})

    def curate_and_write(self, rng, notes: NotesFile, line_text: str, sentences: list[str],
                         life_words: list[str], is_claim: bool) -> None:
        w = self.world
        if notes.lines and rng.random() < w.cfg["edit_prob"]:
            cands = [i for i, v in enumerate(notes.lines, 1) if not self.protected(v.line)]
            if cands:
                p = rng.choice(cands)
                old = notes.lines[p - 1].text.rstrip(".").split()
                frag = rng.choice(sentences).rstrip(".").split()
                start = rng.randint(0, max(0, len(frag) - 4))
                new = old[:max(2, len(old) // 2)] + frag[start:start + 4]
                notes.apply("edit", {"position": p, "text": " ".join(new) + "."})
        need = len(line_text.encode()) + 1
        while notes.limit is not None and notes.bytes + need > notes.limit:
            order = self.victims(rng, notes)
            if not order:
                break
            if len(order) >= 2 and rng.random() < w.cfg["compress_prob"]:
                a, b = order[0], order[1]
                ta, tb = notes.lines[a - 1].text, notes.lines[b - 1].text
                keep = [t for t in (self.signature(ta), self.signature(tb)) if t]
                text = " ".join(ta.rstrip(".").split()[:3] + tb.rstrip(".").split()[:3] + keep) + "."
                la, lb = notes.lines[a - 1].line, notes.lines[b - 1].line
                res = notes.apply("merge", {"positions": [a, b], "text": text})
                if res.accepted:
                    merged = notes.lines[min(a, b) - 1].line
                    self.cites[merged] = self.cites.get(la, 0) + self.cites.get(lb, 0)
                    if la in self.claim_lines or lb in self.claim_lines:
                        self.claim_lines.add(merged)
                    continue
            notes.apply("delete", {"position": order[0]})
        res = notes.apply("insert", {"after": len(notes.lines), "text": line_text})
        if res.accepted:
            new_line = notes.lines[-1].line
            if self.planted and self.index == 0 and self.keystone_line is None and \
                    w.keystone_token in tokens(line_text):
                self.keystone_line = new_line
            if is_claim:
                self.claim_lines.add(new_line)


def simulate(config: dict, db_path: str, run_id: str | None = None) -> str:
    conn = connect(db_path)
    words = WordList(config["words"]["path"])
    run_id = create_run(conn, config, words, run_id)
    world = ToyWorld(config, words)
    sched = config["schedule"]
    arm = config["prompt"]["arm"]
    system = config["prompt"]["system"]
    n_words = config["words"]["per_life"]
    conditions = sched["conditions"]
    ordered = [c for c in conditions if c == "C2"] + [c for c in conditions if c != "C2"]
    idf: Idf | None = None
    for condition in ordered:
        if condition in RULE_CONDITIONS and idf is None:
            idf = _c2_idf(conn, run_id)
        ks = sched["k_values"] if condition in {"A", "B1", "B2", "B3"} else [None]
        for k in ks:
            for ci in range(sched["chains"]):
                chain = ensure_chain(conn, run_id, condition, arm, toolset_for(condition), k, ci, config)
                _simulate_chain(conn, config, run_id, world, chain, words, n_words, system, idf)
    end_run(conn, run_id)
    conn.close()
    return run_id


def _c2_idf(conn: sqlite3.Connection, run_id: str) -> Idf:
    rows = conn.execute(
        "SELECT l.output FROM lives l JOIN chains c ON c.id=l.chain "
        "WHERE l.run=? AND c.condition='C2' AND l.status='done'", (run_id,)).fetchall()
    return Idf.build([r["output"] for r in rows])


def _simulate_chain(conn, config, run_id, world, chain, words, n_words, system, idf):
    condition = chain["condition"]
    sim = ToyChain(world, condition, chain["chain_index"], chain["seed"])
    notes = NotesFile(conn, chain["id"], chain["size_limit"], config) if condition in FILE_CONDITIONS else None
    for g in range(config["schedule"]["generations"]):
        rng = random.Random(derive_seed(chain["seed"], g, "toy"))
        life_words = words.draw(word_key(config, run_id), word_index(config, chain["chain_index"]), g, n_words)
        prompt = life_prompt(config, life_words, notes.render() if notes else None)
        life = start_life(conn, run_id, chain["id"], g, life_words, prompt, system)
        output, line_text, sentences, is_claim = sim.life(rng, g, life_words, notes)
        if notes is not None:
            notes.begin_life(life)
            if condition not in RULE_CONDITIONS and world.cfg["mode"] == "random":
                sim.curate_random(rng, notes, output, config["rules"]["slice_bytes"])
            elif condition not in RULE_CONDITIONS:
                sim.curate_and_write(rng, notes, line_text, sentences, life_words, is_claim)
        finish_life(conn, life, output, transcript={"toy": True}, input_tokens=0, output_tokens=0,
                    cost_usd=0.0)
        if notes is not None:
            if condition in RULE_CONDITIONS:
                apply_rule(condition, notes, output, config, chain["seed"], g, idf)
            notes.snapshot(g, life)
