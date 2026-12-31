"""The main-run guard: PREREG.md must record and match every locked file."""
import subprocess

from civ import prereg


def git(root, *args):
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


def setup(tmp_path, prereg_text=None):
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "user.email", "t@example.com")
    git(tmp_path, "config", "user.name", "t")
    (tmp_path / "data").mkdir()
    (tmp_path / "main.yaml").write_text("k: 1\n")
    (tmp_path / "data" / "words.txt").write_text("river\n")
    (tmp_path / "data" / "idf.json").write_text("{}\n")
    h = {n: prereg.file_hash(tmp_path / f) for n, f in
         [("config_sha256", "main.yaml"), ("words_sha256", "data/words.txt"), ("idf_sha256", "data/idf.json")]}
    text = prereg_text if prereg_text is not None else "\n".join(f"- {n}: {v}" for n, v in h.items()) + "\n"
    (tmp_path / "PREREG.md").write_text(text)
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "lock")
    return {"words": {"path": "data/words.txt"}, "metrics": {"idf_path": "data/idf.json"}}


def test_matching_prereg_passes(tmp_path, monkeypatch):
    cfg = setup(tmp_path)
    monkeypatch.setattr(prereg, "ROOT", tmp_path)
    assert prereg.check(cfg, tmp_path / "main.yaml", root=tmp_path) == []


def test_changed_config_is_refused(tmp_path):
    cfg = setup(tmp_path)
    (tmp_path / "main.yaml").write_text("k: 2\n")
    git(tmp_path, "commit", "-qam", "change")
    problems = prereg.check(cfg, tmp_path / "main.yaml", root=tmp_path)
    assert any("does not match config_sha256" in p for p in problems)


def test_missing_hash_and_uncommitted_prereg(tmp_path):
    cfg = setup(tmp_path, prereg_text="nothing recorded\n")
    assert any("does not record" in p for p in prereg.check(cfg, tmp_path / "main.yaml", root=tmp_path))
    (tmp_path / "PREREG.md").write_text("edited\n")
    assert prereg.check(cfg, tmp_path / "main.yaml", root=tmp_path) == [
        "PREREG.md is not committed (or has uncommitted changes)"]


def test_config_names_its_own_key(tmp_path):
    """Run 4: two configs in one preregistration, each under its own key."""
    cfg = setup(tmp_path)
    text = (tmp_path / "PREREG.md").read_text().replace("config_sha256", "config4a_sha256")
    (tmp_path / "PREREG.md").write_text(text)
    git(tmp_path, "commit", "-qam", "rename key")
    assert any("does not record config_sha256" in p for p in prereg.check(cfg, tmp_path / "main.yaml", root=tmp_path))
    cfg["run"] = {"prereg": "PREREG.md", "prereg_config_key": "config4a"}
    assert prereg.check(cfg, tmp_path / "main.yaml", root=tmp_path) == []
