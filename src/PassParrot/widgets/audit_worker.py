# src/PassParrot/widgets/audit_dialog.py
from __future__ import annotations
from PySide6.QtCore import QThread, Signal

class AuditWorker(QThread):
    done = Signal(dict)   # émet le rapport d'audit (dict)
    fail = Signal(str)    # émet un message d'erreur (str)

    def __init__(self, vault, *, online: bool = True, timeout: float = 2.5, parent=None):
        super().__init__(parent)
        self.vault = vault
        self.online = online
        self.timeout = timeout

    def run(self):
        try:
            # IMPORTANT : aucun objet Qt dans ce thread → OK
            report = self.vault.audit(online=self.online, timeout=self.timeout)
            self.done.emit(report)
        except Exception as ex:
            self.fail.emit(str(ex))
