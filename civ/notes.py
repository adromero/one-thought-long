"""The notes file: an ordered list of lines with permanent hidden IDs and version history.

Lives see only 1-based positions. Every operation is validated, applied inside a database
transaction and logged to `ops`, accepted or not.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass

from civ.db import dumps, transaction

TOOLS = ("insert", "edit", "delete", "merge", "move")
PRIMITIVE_TOOLS = ("insert", "delete")


def line_bytes(text: str) -> int:
    return len(text.encode("utf-8")) + 1


@dataclass
class Version:
    id: int
    line: int
    text: str


@dataclass
class ToolResult:
    accepted: bool
    text: str


class Rejected(Exception):
    pass


def _as_int(value) -> int:
    if isinstance(value, bool):
        raise Rejected("bad_args")
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        return int(value.strip())
    raise Rejected("bad_args")


def _as_text(value) -> str:
    if not isinstance(value, str):
        raise Rejected("bad_args")
    if "\n" in value or "\r" in value:
        raise Rejected("newline")
    return value


class NotesFile:
    def __init__(self, conn: sqlite3.Connection, chain: int, size_limit: int | None, config: dict):
        self.conn = conn
        self.chain = chain
        self.limit = size_limit
        self.render_cfg = config["render"]
        self.messages = config["messages"]
        self.life: int | None = None
        self.seq = 0
        row = conn.execute("SELECT version_ids FROM chain_state WHERE chain=?", (chain,)).fetchone()
        ids = json.loads(row["version_ids"]) if row else []
        self.lines: list[Version] = [self._load_version(v) for v in ids]


    def _load_version(self, vid: int) -> Version:
        r = self.conn.execute("SELECT id, line, text FROM line_versions WHERE id=?", (vid,)).fetchone()
        return Version(r["id"], r["line"], r["text"])

    @property
    def bytes(self) -> int:
        return sum(line_bytes(v.text) for v in self.lines)

    def texts(self) -> list[str]:
        return [v.text for v in self.lines]

    def begin_life(self, life: int) -> None:
        self.life = life
        row = self.conn.execute("SELECT MAX(seq) AS s FROM ops WHERE life=?", (life,)).fetchone()
        self.seq = (row["s"] or 0)

    def _save_state(self) -> None:
        self.conn.execute(
            "INSERT INTO chain_state(chain, version_ids) VALUES(?, ?) "
            "ON CONFLICT(chain) DO UPDATE SET version_ids=excluded.version_ids",
            (self.chain, dumps([v.id for v in self.lines])),
        )

    def snapshot(self, generation: int, life: int) -> None:
        with transaction(self.conn):
            self.conn.execute(
                "INSERT INTO snapshots(chain, generation, life, version_ids, bytes) VALUES(?,?,?,?,?)",
                (self.chain, generation, life, dumps([v.id for v in self.lines]), self.bytes),
            )

    def reload(self) -> None:
        """Re-read the working state from the database, after another process (the notes MCP server of
        an external agent CLI) has changed it."""
        row = self.conn.execute("SELECT version_ids FROM chain_state WHERE chain=?", (self.chain,)).fetchone()
        self.lines = [self._load_version(v) for v in (json.loads(row["version_ids"]) if row else [])]

    def restore(self, generation: int | None) -> None:
        """Reset working state to the snapshot at `generation` (None = empty file)."""
        ids: list[int] = []
        if generation is not None:
            row = self.conn.execute(
                "SELECT version_ids FROM snapshots WHERE chain=? AND generation=?",
                (self.chain, generation),
            ).fetchone()
            if row is None:
                raise ValueError(f"no snapshot for chain {self.chain} generation {generation}")
            ids = json.loads(row["version_ids"])
        with transaction(self.conn):
            self.lines = [self._load_version(v) for v in ids]
            self._save_state()


    def render(self) -> str:
        r = self.render_cfg
        out = [r["header"]]
        if not self.lines:
            out.append(r["empty_limited"].format(limit=self.limit) if self.limit
                       else r["empty_unlimited"])
            return "\n".join(out)
        out += [r["line"].format(n=i, text=v.text) for i, v in enumerate(self.lines, 1)]
        out.append(r["footer_limited"].format(used=self.bytes, limit=self.limit) if self.limit
                   else r["footer_unlimited"].format(used=self.bytes))
        return "\n".join(out)

    def render_result(self, message: str) -> str:
        r = self.render_cfg
        remaining = (r["result_remaining_limited"].format(remaining=self.limit - self.bytes)
                     if self.limit else r["result_remaining_unlimited"])
        return f"{message}\n\n{self.render()}\n{remaining}"


    def _check_pos(self, value) -> int:
        p = _as_int(value)
        if not 1 <= p <= len(self.lines):
            raise Rejected(("bad_position", {"position": p, "count": len(self.lines)}))
        return p

    def _check_after(self, value) -> int:
        p = _as_int(value)
        if not 0 <= p <= len(self.lines):
            raise Rejected(("bad_after", {"position": p, "count": len(self.lines)}))
        return p

    def _message(self, key, extra=None) -> str:
        if isinstance(key, tuple):
            key, extra = key
        return self.messages[key].format(**(extra or {}))

    def apply(self, tool: str, args: dict, actor: str = "life", enforce_limit: bool = True) -> ToolResult:
        """Validate and apply one operation. Never raises on bad input from a life."""
        if self.life is None:
            raise RuntimeError("begin_life() must be called before apply()")
        if not isinstance(args, dict):
            args = {}
        before = [v for v in self.lines]
        try:
            plan = self._plan(tool, args)
        except Rejected as e:
            msg = self._message(e.args[0])
            self._log(tool, args, actor, False, msg, None)
            return ToolResult(False, self.render_result(msg))
        new_lines, new_versions, deaths_note = plan
        new_bytes = sum(line_bytes(t) for t in self._texts_of(new_lines, new_versions))
        if enforce_limit and self.limit is not None and new_bytes > self.limit and new_bytes > self.bytes:
            msg = self._message("over_limit", {"would_be": new_bytes, "limit": self.limit})
            self._log(tool, args, actor, False, msg, None)
            return ToolResult(False, self.render_result(msg))
        msg = self.messages["ok"]
        with transaction(self.conn):
            self.seq += 1
            seq = self.seq
            created: dict[int, Version] = {}
            for key, (line_id, text, parents) in new_versions.items():
                if line_id is None:
                    cur = self.conn.execute("INSERT INTO lines(chain, born_life) VALUES(?,?)",
                                            (self.chain, self.life))
                    line_id = cur.lastrowid
                cur = self.conn.execute(
                    "INSERT INTO line_versions(line, life, text, parent_version_ids, created_seq) "
                    "VALUES(?,?,?,?,?)", (line_id, self.life, text, dumps(parents), seq))
                created[key] = Version(cur.lastrowid, line_id, text)
            self.lines = [created[x] if isinstance(x, str) else x for x in new_lines]
            self._save_state()
            self._insert_op(seq, tool, args, actor, True, msg, before, deaths_note)
        return ToolResult(True, self.render_result(msg))

    def _texts_of(self, new_lines, new_versions):
        return [new_versions[x][1] if isinstance(x, str) else x.text for x in new_lines]

    def _plan(self, tool, args):
        """Return (new ordered list with placeholders for new versions, new versions, positions)."""
        lines = list(self.lines)
        if tool == "insert":
            after = self._check_after(args.get("after"))
            text = _as_text(args.get("text"))
            lines.insert(after, "new")
            return lines, {"new": (None, text, [])}, {"before": None, "after": [after + 1]}
        if tool == "edit":
            p = self._check_pos(args.get("position"))
            text = _as_text(args.get("text"))
            old = lines[p - 1]
            lines[p - 1] = "new"
            return lines, {"new": (old.line, text, [old.id])}, {"before": [p], "after": [p]}
        if tool == "delete":
            p = self._check_pos(args.get("position"))
            del lines[p - 1]
            return lines, {}, {"before": [p], "after": None}
        if tool == "merge":
            raw = args.get("positions")
            if not isinstance(raw, list):
                raise Rejected("bad_args")
            ps = sorted({self._check_pos(x) for x in raw})
            if len(ps) < 2:
                raise Rejected("merge_needs_two")
            text = _as_text(args.get("text"))
            parents = [lines[p - 1].id for p in ps]
            keep = [v for i, v in enumerate(lines, 1) if i not in ps]
            at = sum(1 for i in range(1, ps[0]) if i not in ps)
            keep.insert(at, "new")
            return keep, {"new": (None, text, parents)}, {"before": ps, "after": [at + 1]}
        if tool == "move":
            p = self._check_pos(args.get("position"))
            after = self._check_after(args.get("after"))
            if after == p:
                raise Rejected("move_self")
            item = lines[p - 1]
            anchor = lines[after - 1] if after else None
            del lines[p - 1]
            idx = 0 if anchor is None else lines.index(anchor) + 1
            lines.insert(idx, item)
            return lines, {}, {"before": [p], "after": [idx + 1]}
        raise Rejected("bad_args")

    def _insert_op(self, seq, tool, args, actor, accepted, result, before, positions):
        pb = positions["before"] if positions else None
        pa = positions["after"] if positions else None
        tb = [before[p - 1].text for p in pb] if pb else None
        vb = [before[p - 1].id for p in pb] if pb else None
        ta = [self.lines[p - 1].text for p in pa] if pa else None
        va = [self.lines[p - 1].id for p in pa] if pa else None
        self.conn.execute(
            "INSERT INTO ops(life, seq, actor, tool, args, result, accepted, positions_before, "
            "positions_after, text_before, text_after, version_ids_before, version_ids_after) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (self.life, seq, actor, tool, dumps(args), result, int(accepted),
             dumps(pb), dumps(pa), dumps(tb), dumps(ta), dumps(vb), dumps(va)),
        )

    def _log(self, tool, args, actor, accepted, msg, positions):
        with transaction(self.conn):
            self.seq += 1
            self._insert_op(self.seq, tool, args, actor, accepted, msg, self.lines, positions)
