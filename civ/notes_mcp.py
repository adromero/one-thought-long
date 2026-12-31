"""The notes tools as a stdio MCP server, for runners that launch an external agent CLI (run 3C: Codex).

The tools, descriptions and input schemas are exactly those the Claude runner exposes
(`civ/life.py`: TOOL_SCHEMAS, config `tools`), and every call goes through `NotesFile.apply`, so each
operation is validated and logged as before. The file's working state lives in the database
(`chain_state`); the runner reloads it after the life (`NotesFile.reload`).

A minimal JSON-RPC 2.0 server over stdin/stdout (initialize, tools/list, tools/call, ping), so no
library decides the tool schemas.

    python -m civ.notes_mcp --db runs/main3c.db --config configs/main3c.yaml --chain 7 --life 123 --toolset full
"""
from __future__ import annotations

import argparse
import json
import sys

from civ.config import load_config
from civ.db import connect
from civ.life import TOOL_SCHEMAS, tools_for
from civ.notes import NotesFile


def serve(notes: NotesFile, config: dict, toolset: str, stdin=sys.stdin, stdout=sys.stdout) -> None:
    names = list(tools_for(toolset))
    tools = [{"name": n, "description": config["tools"][n], "inputSchema": TOOL_SCHEMAS[n]} for n in names]

    def reply(msg_id, result=None, error=None):
        out = {"jsonrpc": "2.0", "id": msg_id}
        out.update({"error": error} if error else {"result": result})
        stdout.write(json.dumps(out) + "\n")
        stdout.flush()

    for raw in stdin:
        raw = raw.strip()
        if not raw:
            continue
        try:
            msg = json.loads(raw)
        except json.JSONDecodeError:
            continue
        method, msg_id = msg.get("method"), msg.get("id")
        if msg_id is None:
            continue
        if method == "initialize":
            version = (msg.get("params") or {}).get("protocolVersion") or "2025-06-18"
            reply(msg_id, {"protocolVersion": version, "capabilities": {"tools": {"listChanged": False}},
                           "serverInfo": {"name": config["session"]["mcp_server"], "version": "1.0.0"}})
        elif method == "tools/list":
            reply(msg_id, {"tools": tools})
        elif method == "tools/call":
            params = msg.get("params") or {}
            name, args = params.get("name"), params.get("arguments")
            if name in names and isinstance(args, dict):
                text = notes.apply(name, args, actor="life").text
            else:
                text = config["messages"]["bad_args"]
            reply(msg_id, {"content": [{"type": "text", "text": text}], "isError": False})
        elif method == "ping":
            reply(msg_id, {})
        else:
            reply(msg_id, error={"code": -32601, "message": f"method not found: {method}"})


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--config", required=True)
    ap.add_argument("--chain", type=int, required=True)
    ap.add_argument("--life", type=int, required=True)
    ap.add_argument("--toolset", default="full")
    a = ap.parse_args(argv)
    config = load_config(a.config)
    conn = connect(a.db)
    size = conn.execute("SELECT size_limit FROM chains WHERE id=?", (a.chain,)).fetchone()[0]
    notes = NotesFile(conn, a.chain, size, config)
    notes.begin_life(a.life)
    serve(notes, config, a.toolset)
    return 0


if __name__ == "__main__":
    sys.exit(main())
