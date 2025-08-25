# src/PassParrot/widgets/loader_dialog.py
from __future__ import annotations
from PySide6.QtCore import Qt, QEvent, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QDialog, QLabel, QVBoxLayout, QWidget, QHBoxLayout

ACCENT = "#4C6EF5"

class _BusySpinner(QWidget):
    def __init__(self, size: int = 36, parent=None):
        super().__init__(parent)
        self._size = size
        self._step = 0
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WA_TranslucentBackground, True)   # <<< pas de fond
        self.setStyleSheet("background: transparent;")         # <<<
        self._timer = QTimer(self); self._timer.timeout.connect(self._tick); self._timer.start(80)
    def _tick(self): self._step = (self._step + 1) % 12; self.update()
    def paintEvent(self, ev):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing, True)
        r = min(self.width(), self.height()) / 2.0
        p.translate(self.width()/2.0, self.height()/2.0)
        for i in range(12):
            p.save(); p.rotate(i*30); p.translate(0, -r + 6)
            k = (i - self._step) % 12
            alpha = int(255 * (1.0 - (k / 12.0)))
            p.setBrush(QColor(76,110,245, max(70, alpha))); p.setPen(Qt.NoPen)
            p.drawEllipse(-3, -3, 6, 6); p.restore()
        p.end()

class LoaderDialog(QDialog):
    def __init__(self, parent=None, *, title="Audit en cours…", subtitle="Analyse des mots de passe, fuites publiques et réutilisations"):
        super().__init__(parent)
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setModal(False)
        self.setStyleSheet("background: transparent;")  # <<< AUCUN fond sur le dialog

        # carte centrale
        self._card = QWidget(self)            # <<< on garde une réf, on (re)stylise ensuite
        self._card.setObjectName("Card")

        self._spin = _BusySpinner(42, self._card)
        self._title_lbl = QLabel(title, self._card)
        self._title_lbl.setObjectName("LoaderTitle")
        self._sub_lbl = QLabel(subtitle, self._card)
        self._sub_lbl.setObjectName("LoaderSub")
        self._sub_lbl.setWordWrap(True)

        hl = QHBoxLayout(); hl.setContentsMargins(18,18,18,18); hl.setSpacing(14)
        hl.addWidget(self._spin, 0, Qt.AlignVCenter)
        vv = QVBoxLayout(); vv.setContentsMargins(0,0,0,0); vv.setSpacing(4)
        vv.addWidget(self._title_lbl); vv.addWidget(self._sub_lbl)
        hl.addLayout(vv, 1)
        self._card.setLayout(hl)

        root = QVBoxLayout(self); root.setContentsMargins(0,0,0,0)
        root.addWidget(self._card, 0, Qt.AlignCenter)

        # recadrage
        if parent: parent.installEventFilter(self)

        # applique le thème (dark/light) + fond transparent pour les labels
        self._apply_theme_styles()

    # ---------- theming ----------
    def _is_dark(self) -> bool:
        # plus robuste que lightness() pour certains styles
        bg = self.palette().color(self.backgroundRole())
        luma = 0.2126*bg.red() + 0.7152*bg.green() + 0.0722*bg.blue()
        return luma < 128

    def _apply_theme_styles(self):
        dark = self._is_dark()
        bg = "rgba(0,0,0,0.40)" if dark else "rgba(255,255,255,0.85)"
        bd = "rgba(255,255,255,0.14)" if dark else "rgba(0,0,0,0.12)"
        txt = "white" if dark else "#0B1220"
        sub = "rgba(255,255,255,0.85)" if dark else "rgba(0,0,0,0.72)"

        # carte
        self._card.setStyleSheet(f"""
            QWidget#Card {{
                background: {bg};
                border: 1px solid {bd};
                border-radius: 16px;
            }}
        """)
        # labels — forcer background transparent pour contrer tout QSS global
        self._title_lbl.setStyleSheet(f"QLabel#LoaderTitle {{ background: transparent; color: {txt}; font-weight:700; font-size:14px; }}")
        self._sub_lbl.setStyleSheet(f"QLabel#LoaderSub {{ background: transparent; color: {sub}; font-size:12px; }}")

    def event(self, e):
        # si le thème/palette change (dark<->light), on re-stylise
        if e.type() == QEvent.PaletteChange:
            self._apply_theme_styles()
        return super().event(e)

    # ---------- position ----------
    def eventFilter(self, obj, e):
        if obj is self.parent():
            if e.type() in (QEvent.Resize, QEvent.Move, QEvent.WindowStateChange):
                self._recenter()
        return super().eventFilter(obj, e)

    def showEvent(self, e):
        super().showEvent(e); self._recenter()

    def _recenter(self):
        if not self.parent(): return
        self.setGeometry(self.parent().geometry())
