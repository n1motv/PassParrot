# src/PassParrot/widgets/password_qr_dialog.py
from __future__ import annotations
import io
from PySide6.QtWidgets import QDialog, QVBoxLayout, QLabel, QPushButton, QHBoxLayout, QFileDialog, QMessageBox
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap

class PasswordQrDialog(QDialog):
    """
    Affiche un QR code contenant le mot de passe en clair.
    Par sécurité, la fenêtre se ferme automatiquement après `seconds`.
    """
    def __init__(self, title: str, password: str, seconds: int = 30, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"QR code — {title or '(untitled)'}")
        self.setModal(True)
        self._password = password
        self._seconds = int(seconds)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)

        self._warn = QLabel("Anyone can scan this code to get the password. Window closes in 30s.")
        self._warn.setWordWrap(True)
        self._warn.setAlignment(Qt.AlignCenter)
        lay.addWidget(self._warn)

        self._img = QLabel()
        self._img.setAlignment(Qt.AlignCenter)
        self._img.setMinimumSize(260, 260)
        lay.addWidget(self._img, 1)

        row = QHBoxLayout()
        self._save = QPushButton("Save PNG…")
        self._close = QPushButton("Close")
        row.addWidget(self._save)
        row.addWidget(self._close)
        lay.addLayout(row)

        self._save.clicked.connect(self._save_png)
        self._close.clicked.connect(self.accept)

        self._render_qr()

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(1000)

    def _render_qr(self):
        try:
            import qrcode
            img = qrcode.make(self._password, box_size=10, border=2)  # PIL image
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            pm = QPixmap()
            pm.loadFromData(buf.getvalue(), "PNG")
            self._img.setPixmap(pm)
        except Exception as ex:
            self._warn.setText(
                f"Failed to generate QR: {ex}\nInstall: pip install qrcode[pil] pillow"
            )

    def _save_png(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save QR as PNG", "password_qr.png", "PNG images (*.png)")
        if not path:
            return
        try:
            import qrcode
            img = qrcode.make(self._password, box_size=10, border=2)
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            with open(path, "wb") as f:
                f.write(buf.getvalue())
        except Exception as ex:
            QMessageBox.critical(self, "Save failed", str(ex))

    def _tick(self):
        self._seconds -= 1
        if self._seconds <= 0:
            self.accept()
        else:
            self._warn.setText(
                f"Anyone can scan this code to get the password. Window closes in {self._seconds}s."
            )
