"""The notes tools as a stdio MCP server: same tools and schemas, every call through NotesFile."""
import io
import json

from civ.config import ROOT, WordList, load_config
from civ.db import connect
from civ.life import TOOL_SCHEMAS
from civ.notes import NotesFile
from civ.notes_mcp import serve
from civ.runs import create_run, ensure_chain, start_life


def test_initialize_list_call_and_reload(tmp_path):
    config = load_config(ROOT / "configs" / "pilot8.yaml")
    conn = connect(tmp_path / "m.db")
    run = create_run(conn, config, WordList(config["words"]["path"]), "m-1")
    ch = ensure_chain(conn, run, "A", "task", "full", 4, 0, config)
    life = start_life(conn, run, ch["id"], 0, ["a", "b", "c", "d"], "p", "s")
    server_notes = NotesFile(connect(tmp_path / "m.db"), ch["id"], ch["size_limit"], config)
    server_notes.begin_life(life)
    reqs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "insert", "arguments": {"after": 0, "text": "first line"}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "rm", "arguments": {}}}]
    out = io.StringIO()
    serve(server_notes, config, "full", stdin=io.StringIO("\n".join(json.dumps(r) for r in reqs) + "\n"), stdout=out)
    replies = [json.loads(l) for l in out.getvalue().splitlines()]
    assert [r["id"] for r in replies] == [1, 2, 3, 4]
    assert replies[0]["result"]["protocolVersion"] == "2025-06-18"
    tools = {t["name"]: t for t in replies[1]["result"]["tools"]}
    assert set(tools) == {"insert", "edit", "delete", "merge", "move"}
    assert tools["insert"]["inputSchema"] == TOOL_SCHEMAS["insert"] and tools["insert"]["description"] == config["tools"]["insert"]
    assert replies[2]["result"]["content"][0]["text"].startswith("Done.")
    assert replies[3]["result"]["content"][0]["text"] == config["messages"]["bad_args"]
    runner_notes = NotesFile(conn, ch["id"], ch["size_limit"], config)
    runner_notes.lines = []
    runner_notes.reload()
    assert [v.text for v in runner_notes.lines] == ["first line"]
    assert conn.execute("SELECT COUNT(*) FROM ops WHERE life=? AND accepted=1", (life,)).fetchone()[0] == 1
