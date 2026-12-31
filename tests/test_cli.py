from types import SimpleNamespace

import pytest

from civ import __main__ as cli


def args(**kw):
    return SimpleNamespace(**{"no_tls": False, "cert": None, "key": None, **kw})


def test_no_tls_wins():
    assert cli.tls_files(args(no_tls=True, cert="c", key="k")) is None


def test_explicit_pair():
    assert cli.tls_files(args(cert="c.crt", key="k.key")) == ("c.crt", "k.key")
    with pytest.raises(SystemExit):
        cli.tls_files(args(cert="c.crt"))


def test_auto_detect(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setattr(cli, "tailscale_name", lambda: "host.example.ts.net")
    assert cli.tls_files(args()) is None
    (tmp_path / "certs").mkdir()
    (tmp_path / "certs" / "host.example.ts.net.crt").write_text("c")
    assert cli.tls_files(args()) is None
    (tmp_path / "certs" / "host.example.ts.net.key").write_text("k")
    cert, key = cli.tls_files(args())
    assert cert.endswith(".crt") and key.endswith(".key")


def test_tailscale_missing_means_plain_http(monkeypatch):
    def boom():
        raise FileNotFoundError("tailscale")
    monkeypatch.setattr(cli, "tailscale_name", boom)
    assert cli.tls_files(args()) is None
