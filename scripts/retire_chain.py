"""Retire a chain from a run (PREREG2 Amendment 3): it runs no generation after `last_generation`,
and analyses at later generations leave it out. Recorded once in the append-only protocol log.

    .venv/bin/python scripts/retire_chain.py runs/main2.db main2-43004d370a 132 37 "reason"
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from civ.db import connect
from civ.runs import retire_chain, retired_chains


def main() -> int:
    db, run, chain, last, reason = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), sys.argv[5]
    conn = connect(db)
    row = conn.execute("SELECT run FROM chains WHERE id=?", (chain,)).fetchone()
    if row is None or row[0] != run:
        print(f"chain {chain} is not in run {run}", file=sys.stderr)
        return 2
    done = conn.execute("SELECT MAX(generation) FROM lives WHERE chain=? AND status='done'", (chain,)).fetchone()[0]
    if done != last:
        print(f"chain {chain} last finished generation {done}, not {last}", file=sys.stderr)
        return 2
    retire_chain(conn, run, chain, last, reason)
    print(f"retired chain {chain} of {run} after generation {last}: {retired_chains(conn, run)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
