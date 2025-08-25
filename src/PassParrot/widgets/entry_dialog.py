# src/PassParrot/widgets/entry_dialog.py
from __future__ import annotations
import secrets, string, random
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QLineEdit,
    QTextEdit, QPushButton, QFileDialog, QListWidget , QToolButton
)
from PySide6.QtCore import Qt ,QTimer
from ..model import Entry, Attachment
from ..clipboard import copy_then_clear
import re
from typing import List, Tuple, Optional

TYPES = ["login", "secure_note", "card", "identity"]

class EntryDialog(QDialog):
    def __init__(self, entry: Entry | None = None, parent=None):
        super().__init__(parent=parent)
        self.setWindowTitle("Entry")
        self._e = entry or Entry()
        lay = QVBoxLayout(self)

        self._type = QComboBox(); self._type.addItems(TYPES); self._type.setCurrentText(self._e.type or "login")
        lay.addWidget(self._type)

        self._title = QLineEdit(self._e.title); self._title.setPlaceholderText("Title"); lay.addWidget(self._title)
        self._user = QLineEdit(self._e.username); self._user.setPlaceholderText("Username / Email"); lay.addWidget(self._user)

        # ---- Password + œil + bouton Generate ----
        self._pass = QLineEdit(self._e.password)
        self._pass.setPlaceholderText("Password")
        self._pass.setEchoMode(QLineEdit.Password)

        eye = QToolButton()
        eye.setCheckable(True)
        eye.setText("👁")
        eye.setToolTip("Show password")
        eye.setCursor(Qt.PointingHandCursor)
        eye.setMinimumWidth(36)

        def _toggle_pass(checked: bool):
            self._pass.setEchoMode(QLineEdit.Normal if checked else QLineEdit.Password)
            eye.setText("🙈" if checked else "👁")
            eye.setToolTip("Hide password" if checked else "Show password")

        eye.toggled.connect(_toggle_pass)

        self._btnGen = QPushButton("Generate")
        self._btnGen.clicked.connect(self._on_generate_password)

        pwrow = QHBoxLayout()
        pwrow.addWidget(self._pass, 1)
        pwrow.addWidget(eye, 0)
        pwrow.addWidget(self._btnGen, 0)
        lay.addLayout(pwrow)
        # --- Avertissements sécurité / réutilisation ---
        self._pw_warn = QLabel("")
        self._pw_warn.setWordWrap(True)
        self._pw_warn.setStyleSheet("""
            QLabel {
                color: #e03131;           /* rouge */
                background: transparent;
                font-size: 12px;
                padding: 4px 6px;
            }
        """)
        self._pw_warn.hide()
        lay.addWidget(self._pw_warn)
        self._pass.textChanged.connect(self._update_pw_audit)
        QTimer.singleShot(0, self._update_pw_audit)  # audit initial

        # ------------------------------------

        self._url  = QLineEdit(self._e.url); self._url.setPlaceholderText("URL"); lay.addWidget(self._url)
        self._tags = QLineEdit(",".join(self._e.tags)); self._tags.setPlaceholderText("tag1, tag2"); lay.addWidget(self._tags)
        self._notes = QTextEdit(self._e.notes); lay.addWidget(self._notes)

        # card
        self._card_num = QLineEdit(self._e.card_number or ""); self._card_num.setPlaceholderText("Card number")
        self._card_exp = QLineEdit(self._e.card_expiry or ""); self._card_exp.setPlaceholderText("MM/YY")
        self._card_cvv = QLineEdit(self._e.card_cvv or ""); self._card_cvv.setPlaceholderText("CVV")
        lay.addWidget(self._card_num); lay.addWidget(self._card_exp); lay.addWidget(self._card_cvv)

        # identity
        self._full_name = QLineEdit(self._e.full_name or ""); self._full_name.setPlaceholderText("Full name")
        self._email = QLineEdit(self._e.email or ""); self._email.setPlaceholderText("Email")
        self._phone = QLineEdit(self._e.phone or ""); self._phone.setPlaceholderText("Phone")
        self._addr = QLineEdit(self._e.address or ""); self._addr.setPlaceholderText("Address")
        lay.addWidget(self._full_name); lay.addWidget(self._email); lay.addWidget(self._phone); lay.addWidget(self._addr)

        # attachments
        lay.addWidget(QLabel("Attachments"))
        self._att_list = QListWidget(); lay.addWidget(self._att_list)
        btn_add = QPushButton("Add file..."); btn_add.clicked.connect(self._add_file); lay.addWidget(btn_add)
        self._refresh_atts()

        row = QHBoxLayout()
        ok = QPushButton("Save"); ok.clicked.connect(self.accept)
        cancel = QPushButton("Cancel"); cancel.clicked.connect(self.reject)
        row.addWidget(ok); row.addWidget(cancel); lay.addLayout(row)

        self._type.currentTextChanged.connect(self._adjust_visibility)
        self._adjust_visibility(self._type.currentText())

    # ====== Génération & copie du mot de passe ======
    def _clipboard_clear_secs(self) -> int:
        # Essaie de récupérer le réglage depuis la fenêtre principale
        secs = 25
        p = self.parent()
        while p:
            if hasattr(p, "vault"):
                try:
                    secs = int(p.vault.settings.get("clipboard_clear_seconds", 25))
                except Exception:
                    pass
                break
            p = p.parent()
        return secs

    def _gen_password(self, length: int = 20) -> str:
        # sets (évite les caractères ambigus qui posent souvent problème)
        lowers = "abcdefghjkmnpqrstuvwxyz"
        uppers = "ABCDEFGHJKMNPQRSTUVWXYZ"
        digits = "23456789"
        symbols = "!@#$%^&*()-_=+[]{};:,.?"
        pool = lowers + uppers + digits + symbols

        # garantir au moins 1 de chaque
        parts = [
            secrets.choice(lowers),
            secrets.choice(uppers),
            secrets.choice(digits),
            secrets.choice(symbols),
        ]
        # compléter
        for _ in range(length - len(parts)):
            parts.append(secrets.choice(pool))
        random.SystemRandom().shuffle(parts)
        return "".join(parts)
    def _get_vault_ref(self):
        """Remonte jusqu'à la MainWindow pour accéder au coffre."""
        p = self.parent()
        while p:
            if hasattr(p, "vault"):
                return p.vault
            p = p.parent()
        return None

    def _vault_passwords_excluding_self(self) -> List[str]:
        """Récupère tous les mots de passe du coffre sauf l'entrée en cours (pour détecter la réutilisation)."""
        vault = self._get_vault_ref()
        if not vault:
            return []
        pwds = []
        try:
            for e in vault.all():
                if getattr(self._e, "id", None) and e.id == self._e.id:
                    continue
                if e.password:
                    pwds.append(e.password)
        except Exception:
            pass
        return pwds

    def _min_password_len(self) -> int:
        """Lit la longueur minimale depuis les settings du coffre, défaut 12."""
        vault = self._get_vault_ref()
        try:
            return int(vault.settings.get("min_password_length", 12)) if vault else 12
        except Exception:
            return 12

    def _audit_password(self, pwd: str) -> Tuple[bool, list]:
        """
        Retourne (is_strong, issues[])
        Règles:
          - longueur >= seuil (défaut 12)
          - contient au moins un chiffre
          - contient au moins un symbole
          - non réutilisé dans une autre entrée (exact match)
        """
        issues = []
        if not pwd:
            issues.append("Empty password.")
            return (False, issues)

        min_len = self._min_password_len()
        if len(pwd) < min_len:
            issues.append(f"Too short (min {min_len} characters).")

        if not re.search(r"\d", pwd):
            issues.append("No digit found (0–9).")

        if not re.search(r"[^\w\s]", pwd):  # symbole = non alphanumérique/underscore
            issues.append("No symbol found (e.g. !@#$%&*).")

        # Doublon exact
        try:
            existing = self._vault_passwords_excluding_self()
            if pwd in existing:
                issues.append("This password is already used in another entry.")
        except Exception:
            pass

        return (len(issues) == 0, issues)

    def _update_pw_audit(self):
        pwd = self._pass.text() or ""
        is_ok, issues = self._audit_password(pwd)
        if is_ok:
            self._pw_warn.hide()
            self._pw_warn.setText("")
        else:
            bullets = " • " + "\n • ".join(issues)
            self._pw_warn.setText(bullets)
            self._pw_warn.show()

    def _on_generate_password(self):
        pwd = self._gen_password(20)
        self._pass.setText(pwd)
        # copie + auto-effacement (même logique que l'app principale)
        copy_then_clear(pwd, self._clipboard_clear_secs())
    # =================================================

    def _adjust_visibility(self, t: str):
        is_login = t == "login"; is_card = t == "card"; is_id = t == "identity"
        for w in [self._user, self._pass, self._url]:
            w.setVisible(is_login or is_card or is_id)
        for w in [self._card_num, self._card_exp, self._card_cvv]:
            w.setVisible(is_card)
        for w in [self._full_name, self._email, self._phone, self._addr]:
            w.setVisible(is_id)
    

    def _add_file(self):
        p, _ = QFileDialog.getOpenFileName(self, "Add attachment", "", "All files (*)")
        if not p: return
        import pathlib
        data = pathlib.Path(p).read_bytes()
        self._e.attachments.append(Attachment.from_bytes(pathlib.Path(p).name, data))
        self._refresh_atts()

    def _refresh_atts(self):
        self._att_list.clear()
        for a in self._e.attachments:
            try:
                size = len(a.content_b64)//4*3
            except Exception:
                size = 0
            self._att_list.addItem(f"{a.filename} ({size} bytes)")

    def get_entry(self) -> Entry:
        e = Entry(
            id=self._e.id,
            type=self._type.currentText(),
            title=self._title.text().strip(),
            username=self._user.text().strip(),
            password=self._pass.text(),
            url=self._url.text().strip(),
            notes=self._notes.toPlainText().strip(),
            tags=[t.strip() for t in self._tags.text().split(",") if t.strip()],
            card_number=self._card_num.text().strip() or None,
            card_expiry=self._card_exp.text().strip() or None,
            card_cvv=self._card_cvv.text().strip() or None,
            full_name=self._full_name.text().strip() or None,
            email=self._email.text().strip() or None,
            phone=self._phone.text().strip() or None,
            address=self._addr.text().strip() or None,
            attachments=self._e.attachments,
            totp_secret=self._e.totp_secret
        )
        e.created_at = self._e.created_at
        return e
