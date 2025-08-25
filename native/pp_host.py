# native/pp_host.py – Chrome/Firefox Native Messaging Host
# Lit JSON (length-prefixed, little-endian) sur stdin, répond sur stdout.
from __future__ import annotations
import sys, json, struct, pathlib, time
from PySide6.QtNetwork import QLocalSocket
from PySide6.QtCore import QEventLoop, QTimer

SERVER_NAME = "passparrot_ipc_v1"

def _read_msg():
    raw_len = sys.stdin.buffer.read(4)
    if not raw_len:
        return None
    msg_len = struct.unpack("<I", raw_len)[0]
    data = sys.stdin.buffer.read(msg_len)
    return json.loads(data.decode("utf-8"))

def _send_msg(obj):
    raw = json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    sys.stdout.buffer.write(struct.pack("<I", len(raw)))
    sys.stdout.buffer.write(raw)
    sys.stdout.buffer.flush()

def _load_token() -> str:
    # Deviner emplacement token (même répertoire de stockage que l’app)
    # Ici : cherche un fichier 'ipc_token' dans Documents/.passparrot-like ou à côté
    # Ajuste si tu as un storage_root() documenté ; sinon, essaie quelques chemins.
    candidates = []
    # 1) cwd
    candidates.append(pathlib.Path.cwd() / "ipc_token")
    # 2) AppData/Local/PassParrot/ipc_token (Windows)
    candidates.append(pathlib.Path.home() / "AppData/Local/PassParrot/ipc_token")
    # 3) ~/.config/PassParrot/ipc_token (Linux/mac)
    candidates.append(pathlib.Path.home() / ".config/PassParrot/ipc_token")
    for p in candidates:
        try:
            if p.exists():
                return p.read_text(encoding="utf-8").strip()
        except Exception:
            pass
    # Dernier recours : à côté du binaire de l’hôte (packagé)
    p = pathlib.Path(sys.argv[0]).resolve().parent / "ipc_token"
    if p.exists():
        return p.read_text(encoding="utf-8").strip()
    return ""

def _ask_app(req: dict) -> dict:
    tok = _load_token()
    if not tok:
        return {"ok": False, "err": "no_token"}

    # Ajoute token et JSON encode → envoie via QLocalSocket
    sock = QLocalSocket()
    sock.connectToServer(SERVER_NAME)
    if not sock.waitForConnected(500):
        return {"ok": False, "err": "no_app"}

    payload = dict(req)
    payload["token"] = tok
    raw = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    sock.write(raw)
    sock.flush()

    if not sock.waitForReadyRead(1500):
        return {"ok": False, "err": "timeout"}

    reply = bytes(sock.readAll())
    try:
        return json.loads(reply.decode("utf-8"))
    except Exception as ex:
        return {"ok": False, "err": f"bad_reply:{ex}"}

def main():
    while True:
        msg = _read_msg()
        if msg is None:
            break
        # attendu : {"op":"get_logins","origin":"https://..."} etc.
        if msg.get("op") == "get_logins":
            resp = _ask_app(msg)
            _send_msg(resp)
        else:
            _send_msg({"ok": False, "err": "bad_op"})

if __name__ == "__main__":
    main()
