import json
import pytest
from fastapi.testclient import TestClient

from civ.api import create_app
from civ.db import connect
from civ.metrics.compute import compute_all
from civ.toy import simulate


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    from civ.config import ROOT, load_config
    config = load_config(ROOT / "configs" / "toy.yaml")
    config["schedule"].update(chains=2, generations=12)
    db = str(tmp_path_factory.mktemp("api") / "api.db")
    run = simulate(config, db)
    conn = connect(db)
    compute_all(conn, run)
    conn.close()
    return TestClient(create_app(db)), run


def test_runs_and_run_panel(client):
    c, run = client
    assert [r["id"] for r in c.get("/api/runs").json()] == [run]
    info = c.get(f"/api/runs/{run}").json()
    assert info["config_hash"] and info["words_hash"]
    assert {ch["condition"] for ch in info["chains"]} == {"A", "B1", "B2", "B3", "C1", "C2"}
    assert info["budget"]["lives"] == 6 * 2 * 12
    assert {f["condition"] for f in info["frame"]} >= {"A", "B1", "C2"}
    assert {x["b"] for x in info["comparisons"]} == {"B1", "B2", "B3"}
    assert c.get("/api/runs/nope").status_code == 404


def test_series_and_reach(client):
    c, run = client
    fid = c.get(f"/api/runs/{run}/series", params={"name": "fidelity"}).json()
    assert {r["condition"] for r in fid} == {"A", "B1", "B2", "B3", "C1"}
    assert c.get(f"/api/runs/{run}/series", params={"name": "x; drop"}).status_code == 422
    rf = c.get(f"/api/runs/{run}/reach_fidelity").json()
    assert rf and all("reach" in r and "fidelity" in r for r in rf)


def test_flow_and_line_detail(client):
    c, run = client
    chain = next(ch for ch in c.get(f"/api/runs/{run}").json()["chains"] if ch["condition"] == "A")
    flow = c.get(f"/api/chains/{chain['id']}/flow").json()
    assert len(flow["generations"]) == 12
    seg = flow["generations"][-1]["lines"][0]
    assert {"line", "version", "bytes", "born", "anomaly", "net", "text"} <= set(seg)
    assert sum(l["bytes"] for l in flow["generations"][-1]["lines"]) == flow["generations"][-1]["bytes"]
    d = c.get(f"/api/lines/{seg['line']}").json()
    assert d["versions"] and d["ops"] and d["positions"]
    assert d["ops"][0]["tool"] in ("insert", "merge")
    assert c.get("/api/lines/999999").status_code == 404


def test_static_and_headers(client):
    c, _ = client
    r = c.get("/")
    assert r.status_code == 200 and "One Thought Long" in r.text
    assert "default-src 'self'" in r.headers["content-security-policy"]
    for path in ("/app.js", "/style.css", "/vendor/d3.min.js", "/manifest.webmanifest", "/sw.js", "/icon-192.png"):
        assert c.get(path).status_code == 200, path


def test_api_is_read_only(client):
    c, run = client
    assert c.post("/api/runs", json={}).status_code in (404, 405)
    assert c.delete(f"/api/runs/{run}").status_code in (404, 405)


def test_writing_endpoints(client):
    c, run = client
    chains = c.get(f"/api/runs/{run}").json()["chains"]
    a = next(ch for ch in chains if ch["condition"] == "A")
    lives = c.get(f"/api/chains/{a['id']}/lives").json()["lives"]
    assert len(lives) == 12 and lives[0]["generation"] == 0 and len(lives[0]["words"]) == 4
    first = c.get(f"/api/lives/{lives[0]['id']}").json()
    assert first["output"] and first["prev"] is None and first["next"] == lives[1]["id"]
    assert all(line["status"] == "added" for line in first["file"])
    later = c.get(f"/api/lives/{lives[-1]['id']}").json()
    assert later["next"] is None and {l["status"] for l in later["file"]} <= {"same", "added", "edited"}
    assert sum(len(l["text"].encode()) + 1 for l in later["file"]) == later["file_bytes"]
    c2 = next(ch for ch in chains if ch["condition"] == "C2")
    c2life = c.get(f"/api/chains/{c2['id']}/lives").json()["lives"][0]
    assert c.get(f"/api/lives/{c2life['id']}").json()["file"] is None
    assert c.get("/api/lives/999999").status_code == 404


OWNER, STRANGER = "100.64.0.1", "100.64.0.2"


def fake_identify(ip, port):
    return (True, "ok") if ip == OWNER else (False, "only devices on this machine's Tailscale login can use the controls")


@pytest.fixture
def control_client(tmp_path_factory):
    from civ.config import ROOT, load_config
    config = load_config(ROOT / "configs" / "toy.yaml")
    config["schedule"].update(chains=2, generations=3)
    root = tmp_path_factory.mktemp("ctl")
    db = str(root / "main.db")
    simulate(config, db)
    control = root / "control"
    control.mkdir()
    app = create_app(db, control_dir=control, identify=fake_identify)
    return TestClient(app, client=(OWNER, 50000)), TestClient(app, client=(STRANGER, 50000)), control, root


def test_control_requires_the_owners_tailscale_login(control_client):
    _, stranger, control, _ = control_client
    assert stranger.post("/api/control/start", json={"minutes": 60}).status_code == 403
    assert stranger.post("/api/control/stop").status_code == 403
    s = stranger.get("/api/control/status").json()
    assert s["allowed"] is False and "Tailscale login" in s["why_not"]
    assert not (control / "start.json").exists()


def test_control_refuses_other_sites(control_client):
    c, _, control, _ = control_client
    r = c.post("/api/control/start", json={"minutes": 60}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403 and not (control / "start.json").exists()
    ok = c.post("/api/control/start", json={"minutes": 60}, headers={"Origin": "http://testserver"})
    assert ok.status_code == 200
    c.post("/api/control/stop")


def test_owner_check_fails_closed_without_tailscaled(tmp_path):
    from civ.tailnet import owner_check
    allowed, reason = owner_check("100.64.0.1", sock=str(tmp_path / "missing.sock"))
    assert allowed is False and "could not identify" in reason


def test_start_queue_stop_cycle(control_client):
    import fcntl
    c, _, control, root = control_client
    h = {}
    s = c.get("/api/control/status").json()
    assert s["running"] is False and s["queued"] is False and s["allowed"] is True
    r = c.post("/api/control/start", json={"minutes": 5}, headers=h)
    assert r.status_code == 200 and r.json()["minutes"] == 10
    assert json.loads((control / "start.json").read_text()) == {"minutes": 10.0}
    assert c.post("/api/control/start", json={}, headers=h).status_code == 409
    assert c.post("/api/control/stop", headers=h).json()["message"] == "queued start cancelled"
    assert not (control / "start.json").exists()
    lock = open(control / "run.lock", "w")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    try:
        assert c.get("/api/control/status").json()["running"] is True
        assert c.post("/api/control/start", json={}, headers=h).status_code == 409
        assert "next generation boundary" in c.post("/api/control/stop", headers=h).json()["message"]
        assert (root / "main.db.stop").exists()
        assert c.get("/api/control/status").json()["stopping"] is True
    finally:
        fcntl.flock(lock, fcntl.LOCK_UN)
        lock.close()
    assert c.get("/api/control/status").json()["running"] is False


def test_progress_endpoint(client):
    c, run = client
    p = c.get(f"/api/runs/{run}/progress").json()
    assert p["latest_complete_generation"] == 11 and p["chains"] == 12
    assert p["timeline"][-1]["lives"] == 12 * 12 and p["chunks"] == []
    assert {x["condition"] for x in p["completion"]} == {"A", "B1", "B2", "B3", "C1", "C2"}
    assert any(x["name"] == "fidelity" for x in p["summary"]) and p["interim"] is None


def test_archive_is_served_read_only_beside_the_current_run(control_client, tmp_path):
    from civ.db import connect as db_connect
    owner, _, control, root = control_client
    current = tmp_path / "main2.db"
    db_connect(current).close()
    app = create_app(str(current), control_dir=control, identify=fake_identify,
                     archives={"run1": str(root / "main.db")})
    c = TestClient(app, client=(OWNER, 50000))
    assert c.get("/api/runs").json() == []
    assert c.get("/api/control/status").json()["run"] is None
    archived = c.get("/run1/api/runs").json()
    assert archived and archived[0]["id"]
    s = c.get("/run1/api/control/status").json()
    assert s["allowed"] is False and "archived" in s["why_not"]
    assert c.post("/run1/api/control/start", json={"minutes": 60}).status_code == 403
    assert not (control / "start.json").exists()
    assert c.get("/run1/").status_code == 200 and "One Thought Long" in c.get("/run1/").text

