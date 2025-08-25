# src/PassParrot/widgets/settings_dialog.py
from __future__ import annotations
from pathlib import Path
from typing import Optional
from PySide6.QtGui import QPalette, QColor
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QLabel, QSpinBox, QPushButton, QHBoxLayout, QComboBox,
    QGroupBox, QLineEdit, QFileDialog, QCheckBox, QMessageBox
)
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices

# Stockage portable
from ..paths import storage_root, write_portable_dir, write_portable_flag, migrate_storage

# 2FA (TOTP)
from ..registry import (
    totp_enabled, totp_enforce, totp_generate, totp_set,
    verify_totp_code, totp_provisioning_uri
)


class SettingsDialog(QDialog):
    def __init__(self, settings: dict, theme: str, parent=None):
        super().__init__(parent=parent)
        self.setWindowTitle("Settings")
        self._settings = settings
        self._theme = theme
        self._username: Optional[str] = getattr(getattr(parent, "session", None), "username", None)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(12)

        # ─────────────────────────────────────
        # General (security/appearance)
        # ─────────────────────────────────────
        gb_general = QGroupBox("General")
        lay_gen = QVBoxLayout(gb_general)
        lay_gen.setSpacing(8)

        lbl_lock = QLabel("Auto-lock (minutes, 0 = off)")
        self._lock = QSpinBox()
        self._lock.setRange(0, 120)
        self._lock.setValue(int(settings.get("auto_lock_minutes", 5)))

        lbl_clip = QLabel("Clipboard clear (seconds)")
        self._clip = QSpinBox()
        self._clip.setRange(1, 300)
        self._clip.setValue(int(settings.get("clipboard_clear_seconds", 25)))

        # Seuil pour l’audit de mot de passe (EntryDialog)
        lbl_minlen = QLabel("Minimum password length (used by password strength audit)")
        self._minlen = QSpinBox()
        self._minlen.setRange(6, 64)
        self._minlen.setValue(int(settings.get("min_password_length", 12)))

        # Thème
        lbl_theme = QLabel("Theme")
        self._themeBox = QComboBox()
        self._themeBox.addItems(["dark", "light"])
        self._themeBox.setCurrentText(theme)

        for sp in (self._lock, self._clip, self._minlen):
            sp.setButtonSymbols(sp.ButtonSymbols.UpDownArrows)
            sp.lineEdit().setTextMargins(0, 0, 26, 0)

        lay_gen.addWidget(lbl_lock)
        lay_gen.addWidget(self._lock)
        lay_gen.addWidget(lbl_clip)
        lay_gen.addWidget(self._clip)
        lay_gen.addWidget(lbl_minlen)
        lay_gen.addWidget(self._minlen)
        lay_gen.addWidget(lbl_theme)
        lay_gen.addWidget(self._themeBox)

        root.addWidget(gb_general)

        # ─────────────────────────────────────
        # Portable / Storage location
        # ─────────────────────────────────────
        gb_store = QGroupBox("Portable / Storage location")
        lay_store = QVBoxLayout(gb_store)
        lay_store.setSpacing(8)

        self._chk_flag = QCheckBox("Enable portable flag next to the executable")
        self._chk_flag.setToolTip("Create 'PassParrot.portable' near the app to store data beside it (USB friendly).")

        row_dir = QHBoxLayout()
        self._dir_edit = QLineEdit(str(storage_root()))
        self._dir_btn = QPushButton("Choose folder…")
        self._dir_open = QPushButton("Open folder")
        row_dir.addWidget(self._dir_edit, 1)
        row_dir.addWidget(self._dir_btn, 0)
        row_dir.addWidget(self._dir_open, 0)

        self._migrate_btn = QPushButton("Migrate current data to selected folder")
        self._apply_btn = QPushButton("Apply storage settings")

        lay_store.addWidget(self._chk_flag)
        lay_store.addLayout(row_dir)
        lay_store.addWidget(self._migrate_btn)
        lay_store.addWidget(self._apply_btn)

        root.addWidget(gb_store)

        # ─────────────────────────────────────
        # Security — Two-Factor Authentication (TOTP)
        # ─────────────────────────────────────
        gb_2fa = QGroupBox("Security — Two-Factor Authentication (TOTP)")
        lay_2fa = QVBoxLayout(gb_2fa)
        lay_2fa.setSpacing(8)

        self._chk_2fa_enable = QCheckBox("Enable 2FA (TOTP)")
        self._chk_2fa_enforce = QCheckBox("Require 2FA at sign-in (password + code)")

        row_2fa_buttons = QHBoxLayout()
        self._btn_2fa_gen = QPushButton("Generate / Reset secret")
        self._btn_2fa_qr = QPushButton("Show QR for Authenticator")
        row_2fa_buttons.addWidget(self._btn_2fa_gen)
        row_2fa_buttons.addWidget(self._btn_2fa_qr)

        row_2fa_test = QHBoxLayout()
        self._ed_2fa_code = QLineEdit()
        self._ed_2fa_code.setPlaceholderText("Enter a 6-digit code to test")
        self._ed_2fa_code.setMaxLength(8)
        self._btn_2fa_test = QPushButton("Test code")
        row_2fa_test.addWidget(self._ed_2fa_code, 1)
        row_2fa_test.addWidget(self._btn_2fa_test, 0)

        lay_2fa.addWidget(self._chk_2fa_enable)
        lay_2fa.addWidget(self._chk_2fa_enforce)
        lay_2fa.addLayout(row_2fa_buttons)
        lay_2fa.addLayout(row_2fa_test)

        root.addWidget(gb_2fa)

        # ─────────────────────────────────────
        # Bottom actions
        # ─────────────────────────────────────
        row_actions = QHBoxLayout()
        ok = QPushButton("Save")
        ok.clicked.connect(self._accept)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        row_actions.addWidget(ok)
        row_actions.addWidget(cancel)
        root.addLayout(row_actions)

        # ── Connections (storage)
        self._dir_btn.clicked.connect(self._pick_dir)
        self._dir_open.clicked.connect(self._open_storage_folder)
        self._apply_btn.clicked.connect(self._apply_storage)
        self._migrate_btn.clicked.connect(self._migrate_now)

        # ── Init 2FA section
        self._init_2fa_ui()

        # ── Connections (2FA)
        self._chk_2fa_enable.toggled.connect(self._apply_2fa_ui)
        self._btn_2fa_gen.clicked.connect(self._do_2fa_generate)
        self._btn_2fa_qr.clicked.connect(self._do_2fa_qr)
        self._btn_2fa_test.clicked.connect(self._do_2fa_test)

        self._style_checkboxes()

    # ─────────────────────────────────────
    # Storage helpers
    # ─────────────────────────────────────
    def _pick_dir(self):
        d = QFileDialog.getExistingDirectory(self, "Select storage directory", self._dir_edit.text())
        if d:
            self._dir_edit.setText(d)

    def _open_storage_folder(self):
        try:
            QDesktopServices.openUrl(QUrl.fromLocalFile(self._dir_edit.text()))
        except Exception as ex:
            QMessageBox.critical(self, "Open folder", f"Failed to open folder:\n{ex}")

    def _apply_storage(self):
        target = Path(self._dir_edit.text()).expanduser().resolve()
        try:
            target.mkdir(parents=True, exist_ok=True)
            write_portable_dir(target)                      # fichier JSON à côté de l'exe
            write_portable_flag(self._chk_flag.isChecked()) # flag portable on/off
        except Exception as ex:
            QMessageBox.critical(self, "Storage", f"Failed to apply storage settings:\n{ex}")
            return
        QMessageBox.information(self, "Storage", "Storage settings applied.\nRestart is recommended.")

    def _migrate_now(self):
        old = storage_root()
        new = Path(self._dir_edit.text()).expanduser().resolve()
        if old == new:
            QMessageBox.information(self, "Migration", "Source and destination are the same.")
            return
        try:
            new.mkdir(parents=True, exist_ok=True)
            migrate_storage(old, new, overwrite=False)
        except Exception as ex:
            QMessageBox.critical(self, "Migration", f"Migration failed:\n{ex}")
            return
        QMessageBox.information(self, "Migration", f"Data copied from:\n{old}\n→ to:\n{new}\n(Existing files kept)")

    # ─────────────────────────────────────
    # 2FA helpers
    # ─────────────────────────────────────
    def _init_2fa_ui(self):
        """Initialize 2FA checkboxes from registry (disable section if username unknown)."""
        uname = self._username
        if not uname:
            # Pas d’utilisateur connu : désactiver toute la section
            for w in (self._chk_2fa_enable, self._chk_2fa_enforce,
                      self._btn_2fa_gen, self._btn_2fa_qr,
                      self._ed_2fa_code, self._btn_2fa_test):
                w.setEnabled(False)
            return

        try:
            self._chk_2fa_enable.setChecked(totp_enabled(uname))
            self._chk_2fa_enforce.setChecked(totp_enforce(uname))
        except Exception:
            # si erreur de lecture, on laisse par défaut (désactivé)
            self._chk_2fa_enable.setChecked(False)
            self._chk_2fa_enforce.setChecked(False)

        self._apply_2fa_ui()

    def _apply_2fa_ui(self):
        on = self._chk_2fa_enable.isChecked()
        # On autorise "Generate / Reset" même si off (ça va activer en générant)
        self._chk_2fa_enforce.setEnabled(on)
        self._btn_2fa_gen.setEnabled(True)
        self._btn_2fa_qr.setEnabled(on)
        self._ed_2fa_code.setEnabled(on)
        self._btn_2fa_test.setEnabled(on)

    def _do_2fa_generate(self):
        uname = self._username
        if not uname:
            return
        try:
            totp_generate(uname)  # active + génère un nouveau secret
            self._chk_2fa_enable.setChecked(True)
            self._apply_2fa_ui()
            QMessageBox.information(
                self, "2FA",
                "New TOTP secret generated.\nPair your Authenticator using the QR."
            )
        except Exception as ex:
            QMessageBox.critical(self, "2FA", str(ex))

    def _do_2fa_qr(self):
        uname = self._username
        if not uname:
            return
        try:
            uri = totp_provisioning_uri(uname)
            # Affiche le QR via ton dialog générique (même que pour les mots de passe)
            try:
                from .password_qr_dialog import PasswordQrDialog
                dlg = PasswordQrDialog("TOTP Setup", uri, seconds=120, parent=self)
                dlg.exec()
            except Exception:
                # Fallback minimal si dialog indisponible
                QMessageBox.information(self, "TOTP URI", f"otpauth URI:\n{uri}\n\n(Install QR dialog)")
        except Exception as ex:
            QMessageBox.critical(self, "2FA", str(ex))

    def _do_2fa_test(self):
        uname = self._username
        if not uname:
            return
        code = (self._ed_2fa_code.text() or "").strip()
        ok = False
        try:
            ok = verify_totp_code(uname, code)
        except Exception:
            ok = False
        QMessageBox.information(self, "2FA test", "Code valid ✅" if ok else "Invalid code ❌")

    # ─────────────────────────────────────
    # Save / expose theme
    # ─────────────────────────────────────
    def event(self, e):
        if e.type() == QEvent.PaletteChange:
            try:
                self._style_checkboxes()
            except Exception:
                pass
        return super().event(e)

    def _style_checkboxes(self):
        # Détermine si la palette est sombre
        c = self.palette().color(QPalette.Window)
        luma = 0.2126*c.red() + 0.7152*c.green() + 0.0722*c.blue()
        dark = luma < 128

        if dark:
            ind_border     = "rgba(255,255,255,0.60)"
            ind_border_hov = "rgba(255,255,255,0.85)"
            ind_bg         = "rgba(255,255,255,0.08)"
            ind_checked    = "#4C6EF5"
            text_color     = "rgba(255,255,255,0.90)"
        else:
            ind_border     = "rgba(0,0,0,0.45)"
            ind_border_hov = "rgba(0,0,0,0.75)"
            ind_bg         = "rgba(0,0,0,0.04)"
            ind_checked    = "#4C6EF5"
            text_color     = "#0B1220"

        sheet = f"""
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
                background: {ind_checked};
                border-color: {ind_checked};
            }}
        """
        for cb in (self._chk_flag, self._chk_2fa_enable, self._chk_2fa_enforce):
            cb.setStyleSheet(sheet)

    def _accept(self):
        # Settings
        self._settings["auto_lock_minutes"] = int(self._lock.value())
        self._settings["clipboard_clear_seconds"] = int(self._clip.value())
        self._settings["min_password_length"] = int(self._minlen.value())
        self._theme = self._themeBox.currentText()

        # 2FA flags persistés
        if self._username:
            try:
                totp_set(
                    self._username,
                    enabled=self._chk_2fa_enable.isChecked(),
                    enforce=self._chk_2fa_enforce.isChecked()
                )
            except Exception:
                # on ignore les erreurs de persistance 2FA ici (le reste des settings reste sauvé)
                pass

        self.accept()

    def theme(self) -> str:
        return self._theme
