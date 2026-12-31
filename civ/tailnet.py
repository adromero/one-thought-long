"""Who is connecting, according to the local tailscaled (its LocalAPI over the Unix socket).

The viewer binds the Tailscale address only, so every client address is a tailnet address that
tailscaled can name. Run controls accept a client only if its node belongs to the same Tailscale
login as this machine and carries no tags (tagged servers are owned by their tags, not a person).
Any error fails closed.
"""
from __future__ import annotations

import http.client
import json
import socket
from urllib.parse import quote

SOCKET = "/var/run/tailscale/tailscaled.sock"


class _UnixConnection(http.client.HTTPConnection):
    def __init__(self, path: str, timeout: float = 2.0):
        super().__init__("local-tailscaled.sock", timeout=timeout)
        self.unix_path = path

    def connect(self):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(self.timeout)
        s.connect(self.unix_path)
        self.sock = s


def localapi(path: str, sock: str = SOCKET) -> dict:
    conn = _UnixConnection(sock)
    try:
        conn.request("GET", f"/localapi/v0/{path}", headers={"Host": "local-tailscaled.sock"})
        resp = conn.getresponse()
        body = resp.read()
        if resp.status != 200:
            raise RuntimeError(f"tailscaled {path.split('?')[0]}: HTTP {resp.status}")
        return json.loads(body)
    finally:
        conn.close()


def owner_check(ip: str, port: int = 1, sock: str = SOCKET) -> tuple[bool, str]:
    """(allowed, reason). Allowed when the client's node is an untagged node of this machine's login."""
    try:
        me = localapi("status?peers=false", sock)["Self"]["UserID"]
        addr = f"[{ip}]:{port}" if ":" in ip else f"{ip}:{port}"
        who = localapi(f"whois?addr={quote(addr)}", sock)
    except Exception as e:
        return False, f"could not identify this device on Tailscale ({type(e).__name__})"
    if who.get("Node", {}).get("Tags"):
        return False, "tagged Tailscale devices cannot use the controls"
    if who.get("UserProfile", {}).get("ID") != me:
        return False, "only devices on this machine's Tailscale login can use the controls"
    return True, "ok"
