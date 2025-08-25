# src/PassParrot/ipc.py
from __future__ import annotations
import json, os
from typing import Any, Dict, List
from PySide6.QtCore import QObject, QByteArray, QIODevice, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

SERVER_NAME = "passparrot_ipc_v1"

def _clean_server_name():
    # Windows/Unix : QLocalServer réutilise le nom ; si un ancien serveur traine, on le retire
    try:
        QLocalServer.removeServer(SERVER_NAME)
    except Exception:
        pass

class IpcServer(QObject):
    # log éventuel
    error = Signal(str)

    def __init__(self, mainwindow, token: str):
        super().__init__(mainwindow)
        self.win = mainwindow
        self.token = token
        self.server = QLocalServer(self)
        _clean_server_name()
        if not self.server.listen(SERVER_NAME):
            self.error.emit("Cannot listen on IPC server")
        self.server.newConnection.connect(self._on_new_conn)

    def _on_new_conn(self):
        sock: QLocalSocket = self.server.nextPendingConnection()
        sock.readyRead.connect(lambda s=sock: self._on_read(s))
        sock.errorOccurred.connect(lambda *_: sock.close())

    def _send(self, sock: QLocalSocket, obj: Dict[str, Any]):
        data = json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        sock.write(QByteArray(data))
        sock.flush()
        sock.waitForBytesWritten(1000)
        sock.disconnectFromServer()

    def _on_read(self, sock: QLocalSocket):
        try:
            raw = bytes(sock.readAll())
            req = json.loads(raw.decode("utf-8"))
            if req.get("token") != self.token:
                return self._send(sock, {"ok": False, "err": "unauthorized"})
            if getattr(self.win, "_is_locked", False):
                return self._send(sock, {"ok": False, "err": "locked"})

            op = req.get("op")
            if op == "get_logins":
                origin = (req.get("origin") or "").strip().lower()
                results: List[Dict[str, Any]] = []
                for e in self.win.vault.find(origin):
                    # filtre basique domaine/url
                    if origin and (origin not in (e.url or "").lower()):
                        continue
                    results.append({
                        "id": e.id, "title": e.title, "username": e.username,
                        "password": e.password, "url": e.url
                    })
                return self._send(sock, {"ok": True, "results": results})

            return self._send(sock, {"ok": False, "err": "bad_op"})
        except Exception as ex:
            return self._send(sock, {"ok": False, "err": str(ex)})

def start_ipc_server(mainwindow, token: str) -> IpcServer:
    return IpcServer(mainwindow, token)
