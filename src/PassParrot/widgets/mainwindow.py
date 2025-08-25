# src/PassParrot/widgets/mainwindow.py
from __future__ import annotations
from importlib.resources import as_file
import json ,os
import pathlib
import time
import threading
from PySide6.QtGui import QKeyEvent,QPalette, QColor, QIcon, QPixmap, QPainter
from pathlib import Path
from ..paths import ensure_dirs
from importlib.resources import files
from PySide6.QtCore import QFile,  QObject , Qt, Signal, QEvent, QTimer, QSize
from importlib.resources import files, as_file
from PySide6.QtWidgets import (
    QAbstractItemView, QMainWindow, QWidget, QVBoxLayout, QListWidget, QToolBar, QStatusBar, QLabel,
    QLineEdit, QPushButton, QFileDialog, QMessageBox, QMenuBar, QComboBox, QListWidgetItem,
    QSizePolicy, QHBoxLayout, QCheckBox, QGraphicsBlurEffect, QInputDialog, QApplication, QDialog
) 
from ..ipc import start_ipc_server
from ..paths import storage_root
from pathlib import Path
from ..auth import Session
from ..vault import Vault
from ..model import Entry
from .entry_dialog import EntryDialog
from .settings_dialog import SettingsDialog
from .entry_details import EntryDetailsDialog
from ..clipboard import copy_then_clear
from ..totp import current_totp
from ..import_export import (
    export_csv_logins, import_csv_logins, export_json_all,
    export_encrypted, import_encrypted
)
from ..registry import set_theme
from .audit_dialog import AuditDialog
from .loader_dialog import LoaderDialog
from .audit_worker import AuditWorker

try:
    import pyautogui
except Exception:
    pyautogui = None

try:
    from PySide6.QtSvg import QSvgRenderer
except Exception:
    QSvgRenderer = None  # on gère le fallback


class MainWindow(QMainWindow):
    userActivity = Signal()

    def __init__(self, session: Session):
        super().__init__()
        self.session = session
        self.setWindowTitle(f"PassParrot — {session.username}")
        # Icône de fenêtre (en plus de l’icône globale de l’app)
        try:
            logo_res = files("PassParrot.resources.icons").joinpath("logo.png")
            with as_file(logo_res) as p:
                self.setWindowIcon(QIcon(str(p)))
        except Exception:
            pass

        self.resize(1100, 700)
        
        self._vault_name = "default"
        self.vault = Vault(session.username, self._vault_name)
        self.vault.load(session.master_password, session.keyfile_bytes)
        # Démarre l’IPC (lit le token écrit par app.py)
        try:
            tok = (Path(storage_root()) / "ipc_token").read_text(encoding="utf-8").strip()
            self._ipc = start_ipc_server(self, tok)
        except Exception:
            self._ipc = None

        # --- center ---
        central = QWidget()
        lay = QVBoxLayout(central)
        self.setCentralWidget(central)
        # --- HERO / GRAND LOGO DANS LE MAIN ---
        from PySide6.QtWidgets import QFrame

        HERO_LOGO_PX = 110  # taille visible (~110 px), ajuste si tu veux plus grand

        self._hero = QFrame()
        self._hero.setObjectName("Hero")
        hero_h = QHBoxLayout(self._hero)
        hero_h.setContentsMargins(14, 16, 14, 12)
        hero_h.setSpacing(12)

        # Logo
        self._heroLogo = QLabel()
        self._heroLogo.setObjectName("HeroLogo")
        self._heroLogo.setFixedSize(QSize(HERO_LOGO_PX, HERO_LOGO_PX))

        pm = QPixmap()
        try:
            logo_res = files("PassParrot.resources.icons").joinpath("logo.png")
            with as_file(logo_res) as p:
                pm = QPixmap(str(p))
        except Exception:
            pass

        if not pm.isNull():
            # HiDPI friendly
            dpr = self.devicePixelRatioF() if hasattr(self, "devicePixelRatioF") else 1.0
            scaled = pm.scaled(int(HERO_LOGO_PX * dpr), int(HERO_LOGO_PX * dpr),
                            Qt.KeepAspectRatio, Qt.SmoothTransformation)
            scaled.setDevicePixelRatio(dpr)
            self._heroLogo.setPixmap(scaled)

        # Titres
        self._heroTitle = QLabel("PassParrot")
        self._heroTitle.setObjectName("HeroTitle")

        self._heroSubtitle = QLabel("Secure • Simple • Fast")
        self._heroSubtitle.setObjectName("HeroSubtitle")

        txt_v = QVBoxLayout()
        txt_v.setContentsMargins(0, 0, 0, 0)
        txt_v.setSpacing(4)
        txt_v.addWidget(self._heroTitle)
        txt_v.addWidget(self._heroSubtitle)

        hero_h.addWidget(self._heroLogo, 0, Qt.AlignVCenter)
        hero_h.addLayout(txt_v, 1)

        # Insérer l'en-tête AVANT la barre de recherche
        lay.addWidget(self._hero)

        self._search = QLineEdit()
        self._search.setPlaceholderText("Search...")
        self._search.textChanged.connect(self._refresh_list)
        lay.addWidget(self._search)

        self._list = QListWidget()
        self._list.itemDoubleClicked.connect(self._open_details_dblclick)
        self._list.setMouseTracking(True)
        self._list.setSpacing(6)
        self._list.setUniformItemSizes(False)
        self._list.setContentsMargins(0, 0, 0, 0)
        self._list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._list.setResizeMode(QListWidget.Adjust)

        # neutraliser le style natif des items
        self._list.setFocusPolicy(Qt.NoFocus)
        self._list.setSelectionMode(QAbstractItemView.SingleSelection)
        self._list.setStyleSheet("""
            QListWidget { outline: 0; }
            QListWidget::item { background: transparent; border: 0; margin: 6px 8px; }
            QListWidget::item:selected { background: transparent; }
            QListWidget::item:hover { background: transparent; }
        """)
        self._list.itemSelectionChanged.connect(self._sync_row_selection)
        lay.addWidget(self._list)

        # --- overlay "Locked" ---
        self._overlay = QWidget(self.centralWidget())
        self._overlay.hide()
        self._overlay.setAttribute(Qt.WA_TransparentForMouseEvents, False)
        self._overlay.setStyleSheet("background: rgba(0,0,0,0.55); border-radius: 10px;")
        ov = QVBoxLayout(self._overlay)
        ov.setContentsMargins(0, 0, 0, 0)
        ov.addStretch(1)
        lbl = QLabel("🔒  Locked")
        lbl.setStyleSheet("color: #ffffff; font-size: 40px; font-weight: 700; background: transparent; ")
        lbl.setAlignment(Qt.AlignHCenter)
        sub = QLabel("Click Unlock or wait for the dialog")
        sub.setStyleSheet("color: rgba(255,255,255,0.8); font-size: 18px; background: transparent; ")
        sub.setAlignment(Qt.AlignHCenter)
        ov.addWidget(lbl)
        ov.addWidget(sub)
        ov.addStretch(2)
        self._overlay.setGeometry(self.centralWidget().rect())
        self._overlay.raise_()

        # --- toolbar ---
        bar = QToolBar()
        bar.setMovable(False)
        bar.setFloatable(False)
        self.addToolBar(bar)

        row = QWidget()
        row.setObjectName("ActionRow")
        row.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        h = QHBoxLayout(row)

        h.setContentsMargins(8, 8, 8, 8)
        h.setSpacing(10)

        self._selectAll = QCheckBox("Select all")
        self._selectAll.setObjectName("SelectAll")
        self._style_select_all()   # ci-dessous
        self._selectAll.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self._selectAll.toggled.connect(self._toggle_select_all_bool)
        h.addWidget(self._selectAll, 0)

        self._add = QPushButton("Add");       self._add.clicked.connect(self._add_entry)
        self._edit = QPushButton("Edit");     self._edit.clicked.connect(self._edit_entry)
        self._del = QPushButton("Delete");    self._del.clicked.connect(self._del_entry); self._del.setEnabled(False)
        self._copy = QPushButton("Copy password"); self._copy.clicked.connect(self._copy_password)
        self._qr = QPushButton("QR code");     self._qr.clicked.connect(self._show_password_qr)
        self._totp = QPushButton("TOTP code");     self._totp.clicked.connect(self._show_totp)
        self._auto = QPushButton("Auto-Type");     self._auto.clicked.connect(self._auto_type)

        for btn in [self._add, self._edit, self._del, self._copy, self._totp, self._auto, self._qr]:
            btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            h.addWidget(btn, 1)

        self._vaultBox = FlatComboBox()
        self._newVault = QPushButton("New vault...")
        self._delVault = QPushButton("Delete vault...")

        self._vaultBox.currentTextChanged.connect(self._switch_vault)
        self._newVault.clicked.connect(self._create_vault)
        self._delVault.clicked.connect(self._delete_vault)

        self._vaultBox.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._newVault.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._delVault.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        h.addWidget(self._vaultBox, 1)
        h.addWidget(self._newVault, 1)
        h.addWidget(self._delVault, 1)

        bar.addWidget(row)
        self._style_toolbar_checkbox()

        # --- menus ---
        m = QMenuBar(); self.setMenuBar(m)

        fileM = SoftMenu("File", self);     m.addMenu(fileM)
        toolsM = SoftMenu("Tools", self);   m.addMenu(toolsM)
        settingsM = SoftMenu("Settings", self); m.addMenu(settingsM)

        fileM.addAction("Import CSV (logins)").triggered.connect(self._import_csv)
        fileM.addAction("Export CSV (logins)").triggered.connect(self._export_csv)
        fileM.addAction("Export JSON (all)").triggered.connect(self._export_json)
        fileM.addAction("Export Encrypted (all)").triggered.connect(self._export_encrypted)
        fileM.addAction("Import Encrypted (.aegexp)").triggered.connect(self._import_encrypted)
        fileM.addSeparator()
        fileM.addAction("Lock / Unlock now").triggered.connect(self.lock_now)
        fileM.addAction("Quit").triggered.connect(self.close)
        toolsM.addAction("Audit (weak/reused)").triggered.connect(self._audit)
        settingsM.addAction("Preferences").triggered.connect(self._settings)

        # --- status ---
        self._status = QStatusBar()
        self.setStatusBar(self._status)

        # --- Signature centrée (clickable) ---
        sig_left  = QWidget();  sig_left.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        sig_right = QWidget(); sig_right.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

        self._signature = QLabel(
            '<a href="https://github.com/n1motv" style="color:#4C6EF5; text-decoration:none;">Created by N1motv</a>'
        )
        self._signature.setObjectName("Signature")
        self._signature.setTextFormat(Qt.RichText)
        self._signature.setTextInteractionFlags(Qt.TextBrowserInteraction)
        self._signature.setOpenExternalLinks(True)
        self._signature.setCursor(Qt.PointingHandCursor)
        self._signature.setAlignment(Qt.AlignCenter)
        self._signature.setStyleSheet("QLabel#Signature { background: transparent; }")

        # Ordre : [gauche extensible] [signature] [droite extensible] [widgets permanents à droite]
        self._status.addWidget(sig_left, 1)
        self._status.addWidget(self._signature, 0)
        self._status.addWidget(sig_right, 1)

        # Widget permanent à droite : état de verrouillage
        self._last_lock_msg = QLabel("Locked: no")
        self._status.addPermanentWidget(self._last_lock_msg)


        # --- timers / activity ---
        self._pulse = QTimer(); self._pulse.timeout.connect(lambda: self._status.showMessage("", 0)); self._pulse.start(3000)
        self._locking = False
        self._is_locked = False

        for o in [self, central, self._search, self._list, bar, m]:
            o.installEventFilter(self)
        self._search.textChanged.connect(lambda _=None: self.userActivity.emit())

        # init UI
        self._refresh_list()
        self._reload_vault_combo()

    # ---------- vault list persistence ----------

    def _vaults_state_path(self) -> Path:
        base = ensure_dirs() / "state"
        return base / f"{self.session.username}_vaults.json"
    
    def _show_password_qr(self):
        e = self._selected_entry()
        if not e or not e.password:
            QMessageBox.information(self, "QR code", "No password on this entry.")
            return

        # Avertissement sécurité
        if QMessageBox.question(
            self, "QR code",
            "This will display the password as a QR code (plain text) for 30 seconds.\n"
            "Anyone who scans it will know the password. Continue?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        ) != QMessageBox.Yes:
            return

        try:
            from .password_qr_dialog import PasswordQrDialog
        except Exception:
            QMessageBox.warning(
                self, "Missing module",
                "Install QR dependencies:\n\npip install qrcode[pil] pillow"
            )
            return

        dlg = PasswordQrDialog(e.title or "(untitled)", e.password, seconds=30, parent=self)
        dlg.exec()

    def _load_vault_names(self) -> list[str]:
        p = self._vaults_state_path()
        if p.exists():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(data, list) and data:
                    return list(dict.fromkeys(data))
            except Exception:
                pass
        return ["default"]

    def _save_vault_names(self, names: list[str]) -> None:
        names = list(dict.fromkeys(names))
        self._vaults_state_path().write_text(
            json.dumps(names, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )

    def _reload_vault_combo(self) -> None:
        names = self._load_vault_names()
        self._vaultBox.blockSignals(True)
        self._vaultBox.clear()
        self._vaultBox.addItems(names)
        self._vaultBox.blockSignals(False)
        cur = self._vault_name if self._vault_name in names else "default"
        self._vaultBox.setCurrentText(cur)

    # ---------- toolbar checkbox styling ----------
    def _dark_mode(self) -> bool:
        return str(getattr(self, "_theme", "dark")).lower().startswith("dark")

    def _is_dark_palette(self) -> bool:
        c = self.palette().color(self.backgroundRole())
        luma = 0.2126*c.red() + 0.7152*c.green() + 0.0722*c.blue()
        return luma < 128

    def _style_select_all(self):
        dark = self._dark_mode()
        if dark:
            b = "rgba(255,255,255,0.60)"; bh = "rgba(255,255,255,0.85)"; bg = "rgba(255,255,255,0.08)"
        else:
            b = "rgba(0,0,0,0.55)";       bh = "rgba(0,0,0,0.80)";       bg = "rgba(0,0,0,0.04)"
        acc = "#4C6EF5"
        self._selectAll.setStyleSheet(f"""
            QCheckBox#SelectAll {{ background: transparent; }}
            QCheckBox#SelectAll {{ color: {'#E9EDF7' if dark else '#0B1220'}; }}
            QCheckBox#SelectAll::indicator {{
                width: 18px; height: 18px; border-radius: 5px;
                border: 1px solid {b}; background: {bg};
                margin-right: 6px;
            }}
            QCheckBox#SelectAll::indicator:hover {{ border-color: {bh}; }}
            QCheckBox#SelectAll::indicator:checked {{
                background: {acc}; border-color: {acc};
            }}
        """)

    def _style_toolbar_checkbox(self):
        is_dark = self._is_dark_palette()
        if is_dark:
            ind_border     = "rgba(255,255,255,0.55)"
            ind_border_hov = "rgba(255,255,255,0.85)"
            ind_bg         = "rgba(255,255,255,0.06)"
            ind_checked    = "#4C6EF5"
            text_color     = "rgba(255,255,255,0.9)"
        else:
            ind_border     = "rgba(0,0,0,0.45)"
            ind_border_hov = "rgba(0,0,0,0.75)"
            ind_bg         = "rgba(0,0,0,0.04)"
            ind_checked    = "#4C6EF5"
            text_color     = "#0B1220"

        self._selectAll.setStyleSheet(f"""
            QCheckBox {{
                background: transparent;
                color: {text_color};
            }}
            QCheckBox::indicator {{
                width: 16px; height: 16px; border-radius: 4px;
                border: 1px solid {ind_border};
                background: {ind_bg};
                margin-right: 6px;
            }}
            QCheckBox::indicator:hover {{ border-color: {ind_border_hov}; }}
            QCheckBox::indicator:checked {{
                background: {ind_checked}; border-color: {ind_checked};
            }}
        """)

    # ---------- Row widget ----------
    class _RowWidget(QWidget):
        toggled = Signal(bool)

        def __init__(self, entry: Entry, parent=None):
            super().__init__(parent)
            self.entry = entry

            # interaction
            self.setAttribute(Qt.WA_Hover, True)
            self._hover = False
            self._selected = False

            self.setMinimumHeight(54)
            self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

            # widgets
            self.chk = QCheckBox(self)
            self.title = QLabel(entry.title or "(untitled)", self)
            self.sub   = QLabel("  —  ".join([t for t in [entry.username or "", entry.url or ""] if t]), self)

            # type icon – sans background, à droite du checkbox
            self.icon = QLabel(self)
            self.icon.setObjectName("TypeIcon")
            self.icon.setFixedSize(18, 18)
            self.icon.setStyleSheet("QLabel#TypeIcon { background: transparent; }")

            icon_file = {
                "login":       "icon_login.svg",
                "card":        "icon_card.svg",
                "identity":    "icon_identity.svg",
                "secure_note": "icon_secure_note.svg",
            }.get(self.entry.type, "icon_secure_note.svg")

            # Chargement robuste (ressource Qt -> fichier package -> fallback)
            def _load_icon(name: str, size: int) -> QPixmap:
                """
                Charge une icône (SVG/PNG) en cherchant dans :
                  1) package PassParrot.resources.icons (importlib.resources)
                  2) dossiers locaux: ./PassParrot/resources/icons, ./resources/icons, ./icons
                  3) ressource Qt ::/icons/<name>
                - SVG : rendu via QSvgRenderer -> QPixmap (pas besoin de plugin imageformats)
                - PNG/JPG : QPixmap classique
                """

                def _render_svg_to_pixmap(svg_path: str, size_px: int) -> QPixmap:
                    if QSvgRenderer is None:
                        return QPixmap()  # Module QtSvg non dispo
                    renderer = QSvgRenderer(svg_path)
                    if not renderer.isValid():
                        return QPixmap()
                    pm = QPixmap(size_px, size_px)
                    pm.fill(Qt.transparent)
                    painter = QPainter(pm)
                    renderer.render(painter)
                    painter.end()
                    return pm

                candidates: list[str] = []

                # 1) importlib.resources (package installé / PyInstaller avec collect-data)
                try:
                    res = files("PassParrot.resources.icons").joinpath(name)
                    from importlib.resources import as_file
                    with as_file(res) as p:
                        if os.path.exists(p):
                            candidates.append(str(p))
                except Exception:
                    pass

                # 2) chemins locaux fréquents (dev/exe)
                here = Path(__file__).resolve()
                local_dirs = [
                    here.parents[1] / "resources" / "icons",  # .../PassParrot/resources/icons
                    here.parents[2] / "resources" / "icons",  # .../resources/icons
                    here.parents[2] / "icons",  # .../icons
                    Path.cwd() / "resources" / "icons",
                    Path.cwd() / "icons",
                ]
                for d in local_dirs:
                    p = d / name
                    if p.exists():
                        candidates.append(str(p))

                # 3) ressource Qt (si tu compiles un .qrc)
                qrc_path = f":/icons/{name}"
                try:
                    if QFile.exists(qrc_path):
                        candidates.append(qrc_path)
                except Exception:
                    pass

                # Essaie dans l'ordre
                for path in candidates:
                    try:
                        if path.lower().endswith(".svg"):
                            pm = _render_svg_to_pixmap(path, size)
                            if not pm.isNull():
                                return pm
                        else:
                            pm = QPixmap(path)
                            if not pm.isNull():
                                return pm.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                    except Exception:
                        continue

                return QPixmap()  # échec

            pm = _load_icon(icon_file, 18)
            if not pm.isNull():
                self.icon.setPixmap(pm)
            else:
                self.icon.hide()  # pas d’icône → pas de bruit dans la console

            # layout
            h = QHBoxLayout(self)
            h.setContentsMargins(14, 9, 14, 9)
            h.setSpacing(8)

            v = QVBoxLayout()
            v.setContentsMargins(0, 0, 0, 0)
            v.setSpacing(2)
            v.addWidget(self.title)
            v.addWidget(self.sub)

            h.addWidget(self.chk)
            h.addWidget(self.icon)
            h.addSpacing(10)        # marge à droite demandée
            h.addLayout(v, 1)

            self.chk.stateChanged.connect(lambda _: self.toggled.emit(self.chk.isChecked()))
            self._recompute_colors()

        # theming
        def _is_dark(self) -> bool:
            c = self.palette().color(QPalette.Window)
            luma = 0.2126*c.red() + 0.7152*c.green() + 0.0722*c.blue()
            return luma < 128

        def _recompute_colors(self):
            dark = self._is_dark()
            if dark:
                self.c_bg        = QColor("#171B26")
                self.c_bg_hover  = QColor("#1D2332")
                self.c_border    = QColor(255, 255, 255, int(255*0.16))
                self.c_border_h  = QColor(255, 255, 255, int(255*0.28))
                self.c_sel_bg    = QColor("#22315f")
                self.c_sel_bd    = QColor("#4C6EF5")
                self.c_title     = QColor("#E9EDF7")
                self.c_sub       = QColor("#9AA6BF")
                ind_border       = "rgba(255,255,255,0.60)"
                ind_border_hov   = "rgba(255,255,255,0.85)"
                ind_bg           = "rgba(255,255,255,0.08)"
                ind_checked      = "#4C6EF5"
            else:
                self.c_bg        = QColor("#FFFFFF")
                self.c_bg_hover  = QColor("#F6F8FF")
                self.c_border    = QColor(0, 0, 0, int(255*0.14))
                self.c_border_h  = QColor(0, 0, 0, int(255*0.22))
                self.c_sel_bg    = QColor("#EEF3FF")
                self.c_sel_bd    = QColor("#4C6EF5")
                self.c_title     = QColor("#0B1220")
                self.c_sub       = QColor("#5B667A")
                ind_border       = "rgba(0,0,0,0.45)"
                ind_border_hov   = "rgba(0,0,0,0.70)"
                ind_bg           = "rgba(0,0,0,0.04)"
                ind_checked      = "#4C6EF5"

            self.title.setStyleSheet(
                f"QLabel {{ color: {self.c_title.name()}; font-weight: 600; font-size: 14px; background: transparent; }}"
            )
            self.sub.setStyleSheet(
                f"QLabel {{ color: {self.c_sub.name()}; font-size: 12px; background: transparent; }}"
            )
            self.chk.setStyleSheet(f"""
                QCheckBox {{ background: transparent; }}
                QCheckBox::indicator {{
                    width: 18px; height: 18px; border-radius: 5px;
                    border: 1px solid {ind_border};
                    background: {ind_bg};
                    margin: 2px 8px 2px 4px;
                }}
                QCheckBox::indicator:hover {{ border-color: {ind_border_hov}; }}
                QCheckBox::indicator:checked {{
                    background: {ind_checked};
                    border-color: {ind_checked};
                }}
            """)
            self.update()

        def set_selected(self, on: bool):
            if self._selected != on:
                self._selected = on
                self.update()

        # hover + palette change
        def event(self, e):
            t = e.type()
            if t == QEvent.HoverEnter:
                self._hover = True;  self.update()
            elif t == QEvent.HoverLeave:
                self._hover = False; self.update()
            elif t == QEvent.PaletteChange:
                self._recompute_colors()
            return super().event(e)

        # paint
        def paintEvent(self, ev):
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing, True)

            rect = self.rect().adjusted(1, 1, -1, -1)
            r = 10

            fill = self.c_sel_bg if self._selected else (self.c_bg_hover if self._hover else self.c_bg)
            p.setBrush(fill)

            bd = self.c_sel_bd if self._selected else (self.c_border_h if self._hover else self.c_border)
            p.setPen(bd)
            p.drawRoundedRect(rect, r, r)
            p.end()
    def _force_close_secondary_windows(self, except_widget: QWidget | None = None) -> None:
        """Ferme TOUTES les QDialog ouvertes sauf `except_widget` (ex: login)."""
        for w in QApplication.topLevelWidgets():
            if isinstance(w, QDialog) and w is not except_widget:
                try:
                    w.reject()  # propre si supporté
                except Exception:
                    try:
                        w.close()
                    except Exception:
                        pass

    def _present_strict_login_dialog(self) -> bool:
        """Affiche un login strict qui ne peut pas être échappé ; retourne True si déverrouillé."""
        from .login_account import AccountLoginDialog
        dlg = AccountLoginDialog()
        dlg.setParent(self, Qt.Dialog)
        dlg.setWindowModality(Qt.ApplicationModal)

        # Modalité stricte + pas de bouton fermer + garde anti-ESC/close
        dlg.setModal(True)
        dlg.setWindowModality(Qt.ApplicationModal)
        try:
            dlg.setWindowFlag(Qt.WindowCloseButtonHint, False)
        except Exception:
            pass
        guard = _StrictModalGuard(dlg)
        dlg._guard = guard  # empêcher le GC
        dlg.installEventFilter(guard)

        ok = dlg.exec()
        if not ok:
            # L’utilisateur a tenté d’annuler/fermer → on considère l’auth KO
            return False

        try:
            username, master, keyfile_path = dlg.login_info()
        except Exception as ex:
            QMessageBox.critical(self, "Unlock failed", f"Login error: {ex}")
            return False

        try:
            key_bytes = pathlib.Path(keyfile_path).read_bytes() if keyfile_path else self.session.keyfile_bytes
        except Exception as ex:
            QMessageBox.critical(self, "Unlock failed", f"Keyfile error: {ex}")
            return False

        # Tentative de (re)chargement du coffre
        try:
            v = Vault(username, self._vault_name)
            v.load(master, key_bytes)
        except Exception as ex:
            QMessageBox.critical(self, "Unlock failed", str(ex))
            return False

        # Succès → on met à jour la session et l’UI
        self.session.username = username
        self.session.master_password = master
        self.session.keyfile_bytes = key_bytes
        self.vault = v
        self.setWindowTitle(f"PassParrot — {username}")
        return True

    # ---------- helpers ----------
    def _add_row(self, e: Entry):
        it = QListWidgetItem()
        it.setData(Qt.UserRole, e)

        row = self._RowWidget(e, self._list)

        def sync_item():
            it.setData(Qt.UserRole + 1, 1 if row.chk.isChecked() else 0)
            self._update_delete_enabled()

        row.toggled.connect(sync_item)
        it.setData(Qt.UserRole + 1, 0)

        it.setSizeHint(row.sizeHint())
        self._list.addItem(it)
        self._list.setItemWidget(it, row)

    def eventFilter(self, obj, ev):
        WATCH = {
            QEvent.MouseMove, QEvent.MouseButtonPress, QEvent.MouseButtonRelease,
            QEvent.KeyPress, QEvent.KeyRelease, QEvent.Wheel,
            QEvent.HoverMove, QEvent.FocusIn, QEvent.ContextMenu,
            QEvent.Enter, QEvent.Leave, QEvent.TouchBegin, QEvent.TouchUpdate,
            QEvent.InputMethod
        }
        if ev.type() in WATCH:
            self.userActivity.emit()
        return super().eventFilter(obj, ev)

    def _toggle_select_all_bool(self, checked: bool):
        for i in range(self._list.count()):
            it = self._list.item(i)
            row = self._list.itemWidget(it)
            if row:
                row.chk.setChecked(checked)
        self._list.viewport().update()
        self._update_delete_enabled()

    def _any_checked(self) -> bool:
        for i in range(self._list.count()):
            it = self._list.item(i)
            row = self._list.itemWidget(it)
            if row and row.chk.isChecked():
                return True
        return False

    def _update_delete_enabled(self, *args):
        self._del.setEnabled(self._any_checked())

    def _sync_row_selection(self):
        for i in range(self._list.count()):
            it = self._list.item(i)
            row = self._list.itemWidget(it)
            if row:
                row.set_selected(it.isSelected())

    # ---------- visuals ----------
    def _apply_lock_visuals(self, on: bool, mode: str = "blur"):
        if on:
            if mode == "hide":
                self._list.hide()
            else:
                eff = QGraphicsBlurEffect(self._list)
                eff.setBlurRadius(30)
                self._list.setGraphicsEffect(eff)
                self._list.setEnabled(False)
            self._overlay.setGeometry(self.centralWidget().rect())
            self._overlay.show()
            self._overlay.raise_()
        else:
            self._list.setGraphicsEffect(None)
            self._list.setEnabled(True)
            self._list.show()
            self._overlay.hide()

    # ---------- actions ----------
    def _open_details_dblclick(self, item: QListWidgetItem):
        self._list.setCurrentItem(item)
        self._copy_password()
        e = item.data(Qt.UserRole)
        if not e:
            return
        dlg = EntryDetailsDialog(entry=e, parent=self)
        dlg.exec()

    def resizeEvent(self, ev):
        try:
            self._overlay.setGeometry(self.centralWidget().rect())
        except Exception:
            pass
        return super().resizeEvent(ev)

    def _selected_entry(self) -> Entry | None:
        idx = self._list.currentRow()
        if idx < 0:
            return None
        return self._list.item(idx).data(Qt.UserRole)

    def _refresh_list(self):
        q = self._search.text()
        items = self.vault.find(q)
        self._list.clear()
        self._selectAll.setChecked(False)

        for e in items:
            self._add_row(e)

        self._update_delete_enabled()
        self._sync_row_selection()

    def _add_entry(self):
        dlg = EntryDialog(parent=self)
        if dlg.exec():
            e = dlg.get_entry()
            self.vault.add(e)
            self._refresh_list()
            self._save()

    def _edit_entry(self):
        e = self._selected_entry()
        if not e:
            return
        dlg = EntryDialog(entry=e, parent=self)
        if dlg.exec():
            e2 = dlg.get_entry()
            self.vault.update(e2)
            self._refresh_list()
            self._save()

    def _del_entry(self):
        checked_items = []
        for i in range(self._list.count()):
            it = self._list.item(i)
            row = self._list.itemWidget(it)
            if row and row.chk.isChecked():
                checked_items.append(it)

        if not checked_items:
            QMessageBox.information(self, "Delete", "Check one or more items to delete.")
            return

        n = len(checked_items)
        word = "entry" if n == 1 else "entries"
        if QMessageBox.question(self, "Delete", f"Delete {n} selected {word}?") != QMessageBox.Yes:
            return

        for it in checked_items:
            e = it.data(Qt.UserRole)
            if e:
                self.vault.delete(e.id)

        self._selectAll.setChecked(False)
        self._refresh_list()
        self._save()

    def _copy_password(self):
        e = self._selected_entry()
        if not e or not e.password:
            return
        secs = self.vault.settings.get("clipboard_clear_seconds", 25)
        if copy_then_clear(e.password, secs):
            self._status.showMessage(f"Copied. Auto-clear in {secs}s.", 5000)

    def _show_totp(self):
        e = self._selected_entry()
        if not e or not e.totp_secret:
            QMessageBox.information(self, "TOTP", "No TOTP secret on this entry.")
            return
        code = current_totp(e.totp_secret)
        if code:
            QMessageBox.information(self, "TOTP", f"Current code: {code}")
        else:
            QMessageBox.warning(self, "TOTP", "pyotp not available or invalid secret.")

    def _auto_type(self):
        if pyautogui is None:
            QMessageBox.warning(self, "Auto-Type", "pyautogui not available.")
            return
        e = self._selected_entry()
        if not e:
            return
        self._status.showMessage("Auto-type in 3 seconds... focus your browser field.", 3000)

        def worker():
            time.sleep(3.0)
            try:
                pyautogui.typewrite(e.username or "")
                pyautogui.press("tab")
                pyautogui.typewrite(e.password or "")
                pyautogui.press("enter")
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True).start()

    def _import_csv(self):
        p, _ = QFileDialog.getOpenFileName(self, "Import CSV", "", "CSV files (*.csv)")
        if not p:
            return
        for e in import_csv_logins(pathlib.Path(p)):
            self.vault.add(e)
        self._refresh_list()
        self._save()

    def _export_csv(self):
        p, _ = QFileDialog.getSaveFileName(self, "Export CSV (logins)", "logins.csv", "CSV files (*.csv)")
        if not p:
            return
        export_csv_logins(pathlib.Path(p), self.vault.all())

    def _export_json(self):
        p, _ = QFileDialog.getSaveFileName(self, "Export JSON (all)", "vault.json", "JSON files (*.json)")
        if not p:
            return
        export_json_all(pathlib.Path(p), self.vault.all())

    def _export_encrypted(self):
        p, _ = QFileDialog.getSaveFileName(self, "Export Encrypted", "vault.aegexp", "Aegis exports (*.aegexp)")
        if not p:
            return

        # Compat PySide6 diverses versions
        echo_mode = QLineEdit.Password
        pw, ok = QInputDialog.getText(self, "Export password", "Password:", echo_mode)
        if not ok or not pw:
            return

        export_encrypted(pathlib.Path(p), self.vault.all(), pw, self.session.keyfile_bytes)

    def _import_encrypted(self):
        p, _ = QFileDialog.getOpenFileName(self, "Import Encrypted", "", "Aegis exports (*.aegexp)")
        if not p:
            return
        pw, ok = QInputDialog.getText(self, "Import password", "Password:", QLineEdit.Password)
        if not ok or not pw:
            return
        try:
            entries = import_encrypted(pathlib.Path(p), pw, self.session.keyfile_bytes)
            if not entries:
                QMessageBox.warning(self, "Import", "No entries found in this export.")
                return
            for e in entries:
                self.vault.add(e)
            self._refresh_list()
            self._save()
            QMessageBox.information(self, "Import", f"Imported {len(entries)} entries.")
        except Exception as ex:
            QMessageBox.critical(self, "Import failed", str(ex))

    def _audit(self):
        # Empêche plusieurs audits concurrents
        w = getattr(self, "_audit_worker", None)
        if w and w.isRunning():
            try:
                self._audit_loader.raise_(); self._audit_loader.activateWindow()
            except Exception:
                pass
            return

        # 1) Affiche un loader non modal, stylé
        loader = LoaderDialog(self,
            title="Audit en cours…",
            subtitle="Vérification des mots de passe (entropie, fuites connues, réutilisation, ancienneté)…"
        )
        loader.show()
        self._audit_loader = loader

        # 2) Lance l’audit dans un QThread (non bloquant)
        worker = AuditWorker(self.vault, online=True, timeout=3.0, parent=self)
        self._audit_worker = worker

        def _finish(report: dict):
            # ferme le loader
            try:
                loader.close(); loader.deleteLater()
            except Exception:
                pass
            self._audit_loader = None
            self._audit_worker = None

            # ouvre le dialog stylé
            try:
                dlg = AuditDialog(report, self.vault.all(), parent=self)
                dlg.exec()
            except Exception as ex:
                from PySide6.QtWidgets import QMessageBox
                QMessageBox.critical(self, "Audit", str(ex))

        def _fail(msg: str):
            try:
                loader.close(); loader.deleteLater()
            except Exception:
                pass
            self._audit_loader = None
            self._audit_worker = None
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.critical(self, "Audit failed", msg)

        worker.done.connect(_finish)
        worker.fail.connect(_fail)
        worker.start()


    def _save(self):
        try:
            self.vault.save(self.session.master_password, self.session.keyfile_bytes)
        except Exception as ex:
            QMessageBox.critical(self, "Save failed", str(ex))

    # ---------- vault management ----------
    def _create_vault(self):
        name, ok = QInputDialog.getText(self, "New vault", "Vault name:")
        name = (name or "").strip()
        if not ok or not name:
            return
        names = self._load_vault_names()
        if name in names:
            QMessageBox.information(self, "Vault", "This vault already exists.")
            self._vaultBox.setCurrentText(name)
            return
        v = Vault(self.session.username, name)
        try:
            v.save(self.session.master_password, self.session.keyfile_bytes)
        except Exception as ex:
            QMessageBox.critical(self, "Create vault", f"Failed to create vault:\n{ex}")
            return
        names.append(name)
        self._save_vault_names(names)
        self._reload_vault_combo()
        self._vaultBox.setCurrentText(name)

    def _delete_vault(self):
        name = self._vaultBox.currentText().strip() or "default"
        if name == "default":
            QMessageBox.information(self, "Delete vault", "The default vault cannot be deleted.")
            return
        if QMessageBox.question(
            self, "Delete vault",
            f"Delete vault “{name}” and all its data?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        ) != QMessageBox.Yes:
            return
        names = [n for n in self._load_vault_names() if n != name] or ["default"]
        self._save_vault_names(names)
        try:
            v = Vault(self.session.username, name)
            if hasattr(v, "path"):
                p = Path(v.path)
                if p.exists():
                    p.unlink()
        except Exception:
            pass
        self._reload_vault_combo()
        self._vaultBox.setCurrentText("default")
        self._switch_vault("default")

    def _switch_vault(self, name: str):
        name = (name or "").strip() or "default"
        self._vault_name = name
        self.vault = Vault(self.session.username, self._vault_name)
        try:
            self.vault.load(self.session.master_password, self.session.keyfile_bytes)
        except Exception as ex:
            QMessageBox.critical(self, "Open failed", str(ex))
            if name != "default":
                self._vaultBox.setCurrentText("default")
                self._vault_name = "default"
                self.vault = Vault(self.session.username, "default")
                try:
                    self.vault.load(self.session.master_password, self.session.keyfile_bytes)
                except Exception:
                    pass
        self._refresh_list()

    # ---------- settings / theme ----------
    def _settings(self):
        dlg = SettingsDialog(self.vault.settings, getattr(self, "_theme","dark"), parent=self)
        if dlg.exec():
            theme = dlg.theme()
            self.set_theme(theme)
            self._refresh_list()
            self._save()
            self._style_toolbar_checkbox()

    def set_theme(self, theme: str):
        try:
            qss = files("PassParrot.resources.themes").joinpath(f"{theme}.qss").read_text(encoding="utf-8")
        except Exception:
            qss = ""
        self._theme = theme
        from PySide6.QtWidgets import QApplication
        QApplication.instance().setStyleSheet(qss)
        self._style_select_all()
        self._reload_vault_combo()
        set_theme(self.session.username, theme)
        self._style_toolbar_checkbox()

    # ---------- lock ----------
    def lock_now(self):
        if getattr(self, "_locking", False):
            return
        self._locking = True
        self._is_locked = True

        self._last_lock_msg.setText("Locked: yes")

        # 1) Fermer toutes les fenêtres secondaires (dialogs) AVANT d’afficher le login
        self._force_close_secondary_windows(except_widget=None)

        # 2) Visuels de lock (flou + overlay)
        self._apply_lock_visuals(True, mode="blur")

        # 3) Boucle stricte : tant que l'auth n'est pas réussie, on réaffiche le login
        unlocked = False
        while not unlocked:
            unlocked = self._present_strict_login_dialog()
            if not unlocked:
                # Si l'utilisateur ferme/cancel ou se trompe → on relance
                # (la boucle garantit que le login "revient" immédiatement)
                continue

        # 4) Succès → retour à l'état normal
        self._last_lock_msg.setText("Locked: no")
        self._apply_lock_visuals(False)
        self._is_locked = False
        self._locking = False
        self._refresh_list()
        self.userActivity.emit()

    def closeEvent(self, ev):
        try:
            self.session.logout()
        except Exception:
            pass
        return super().closeEvent(ev)

from PySide6.QtWidgets import QComboBox, QFrame
from PySide6.QtCore import Qt

import sys
IS_WIN = sys.platform.startswith("win")

class FlatComboBox(QComboBox):
    def showPopup(self) -> None:
        view = self.view()
        w = view.window()

        flags = Qt.Popup | Qt.FramelessWindowHint
        if hasattr(Qt, "NoDropShadowWindowHint"):
            flags |= Qt.NoDropShadowWindowHint
        w.setWindowFlags(flags)
        view.setFrameShape(QFrame.NoFrame)
        # >>> plus d’ombre sur Windows (pour éviter le halo noir)
        if not IS_WIN:
            view.setGraphicsEffect(None if IS_WIN else make_soft_shadow(view, blur=26, dy=10))
        else:
            view.setGraphicsEffect(None)

        super().showPopup()



from PySide6.QtWidgets import QGraphicsDropShadowEffect
from PySide6.QtGui import QColor, QPalette

def _is_dark_palette(widget) -> bool:
    c = widget.palette().color(QPalette.Window)
    luma = 0.2126*c.red() + 0.7152*c.green() + 0.0722*c.blue()
    return luma < 128

def make_soft_shadow(widget, *, blur=28, dy=8):
    """Applique une ombre douce selon le thème. Remplace l’ombre OS moche."""
    eff = QGraphicsDropShadowEffect(widget)
    eff.setBlurRadius(blur)
    eff.setOffset(0, dy)
    if _is_dark_palette(widget):
        eff.setColor(QColor(0, 0, 0, 70))        # dark: gris très léger
    else:
        eff.setColor(QColor(76, 110, 245, 42))   # light: indigo #4C6EF5 très doux
    widget.setGraphicsEffect(eff)
    return eff

from PySide6.QtWidgets import QMenu
from PySide6.QtCore import Qt

class SoftMenu(QMenu):
    def __init__(self, title, parent=None):
        super().__init__(title, parent)
        flags = Qt.Popup | Qt.FramelessWindowHint
        if hasattr(Qt, "NoDropShadowWindowHint"):
            flags |= Qt.NoDropShadowWindowHint
        self.setWindowFlags(flags)
        # IMPORTANT : pas d'effet graphique ici (sinon artefacts/“noir”)


class _StrictModalGuard(QObject):
    """Bloque ESC et la fermeture de la boîte de login (sécurité douce)."""
    def eventFilter(self, obj, e):
        t = e.type()
        if t == QEvent.KeyPress and isinstance(e, QKeyEvent):
            if e.key() == Qt.Key_Escape:
                return True  # on mange ESC
        if t == QEvent.Close:
            try:
                e.ignore()
            except Exception:
                pass
            return True  # on bloque la fermeture
        return False
