# src/PassParrot/widgets/login_account.py
from __future__ import annotations
import os, pathlib, secrets, re, json, time
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QFileDialog, QMessageBox, QCheckBox, QToolButton
)
from PySide6.QtCore import Qt, QTimer, QEvent
from PySide6.QtGui import QKeyEvent

from ..registry import list_users, create_user, verify_user, default_keyfile_path
from ..registry import totp_enabled, totp_enforce, verify_totp_code
from ..paths import storage_root
from argon2.exceptions import VerifyMismatchError

USERNAME_RE = re.compile(r"^[a-zA-Z0-9_.\-]{3,32}$")  # autorise lettres/chiffres . _ -


# ╔══════════════════════════════════════════════════════════════════╗
# ║                 Fenêtre de blocage avec compte à rebours         ║
# ╚══════════════════════════════════════════════════════════════════╝
class _LockoutDialog(QDialog):
    """Dialog non-fermable qui affiche un compte à rebours mm:ss et bloque l'UI."""
    def __init__(self, seconds: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Trop de tentatives")
        self.setModal(True)
        self._remaining = max(0, int(seconds))

        # Interdire la fermeture (pas de bouton X)
        try:
            self.setWindowFlag(Qt.WindowCloseButtonHint, False)
        except Exception:
            pass
        self.setWindowModality(Qt.ApplicationModal)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 18, 18, 18)
        lay.setSpacing(10)

        self._msg = QLabel("", self)
        self._msg.setAlignment(Qt.AlignCenter)
        self._msg.setWordWrap(True)
        self._msg.setStyleSheet("font-size:14px; font-weight:600;")
        lay.addWidget(self._msg)

        sub = QLabel("Pour des raisons de sécurité, réessayez après l’attente.", self)
        sub.setAlignment(Qt.AlignCenter)
        lay.addWidget(sub)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(1000)

        self._render()

    def _render(self):
        m = self._remaining // 60
        s = self._remaining % 60
        self._msg.setText(f"Limite atteinte : veuillez patienter <b>{m:02d}:{s:02d}</b>.")
        if self._remaining <= 0:
            self._timer.stop()
            # Se ferme automatiquement à la fin → l’utilisateur peut réessayer
            self.accept()

    def _tick(self):
        self._remaining -= 1
        self._render()

    # empêcher toute fermeture manuelle (ESC, Alt+F4, etc.)
    def keyPressEvent(self, e: QKeyEvent):
        if e.key() in (Qt.Key_Escape,):
            e.ignore()
            return
        super().keyPressEvent(e)

    def reject(self):
        # Bloque le "Cancel"/ESC implicite
        pass

    def closeEvent(self, ev):
        # Ignore la fermeture tant que le timer n'est pas fini
        if hasattr(self, "_remaining") and self._remaining > 0:
            try:
                ev.ignore()
                return
            except Exception:
                pass
        super().closeEvent(ev)


# ╔══════════════════════════════════════════════════════════════════╗
# ║                      Boîte de dialogue d’auth                    ║
# ╚══════════════════════════════════════════════════════════════════╝
class AccountLoginDialog(QDialog):
    """
    - Username saisi par l'utilisateur (login & création)
    - Placeholders explicites
    - Vérifs : format username, unicité (création), présence keyfile
    - Limite 5 tentatives / 10 minutes avec compte à rebours non-fermable
    """
    def __init__(self):
        super().__init__()

        self.setWindowTitle("PassParrot – Sign in / Create account")
        self.setObjectName("AuthDialog")
        self.setModal(True)
        self.resize(560, 360)

        # ── Rate limit config
        self._max_attempts = 5
        self._window_secs = 10 * 60  # 10 minutes

        self._mode_create = False
        self._created_username: str | None = None
        self._created_keyfile: str | None = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 20)
        lay.setSpacing(12)

        # ── Username
        self._lblUser = QLabel("Login / Register")
        self._lblUser.setAlignment(Qt.AlignHCenter)
        self._lblUser.setStyleSheet("""
            QLabel {
                font-size: 40px;
                font-weight: bold;
            }
        """)
        self._user = QLineEdit()
        self._user.setPlaceholderText("Enter your username (e.g. N1motv2)")
        self._user.textChanged.connect(self._on_username_changed)
        lay.addWidget(self._lblUser)
        lay.addWidget(self._user)

        # ── Master password + œil
        self._pw, self._pw_eye, row_pw = self._make_password_row("Master password (min 12 chars)")
        lay.addLayout(row_pw)

        # ── Confirmation (création uniquement) + œil (cachée par défaut)
        self._pw2, self._pw2_eye, row_pw2 = self._make_password_row("Confirm master password")
        row_pw2_wrapper = QVBoxLayout()
        row_pw2_wrapper.addLayout(row_pw2)
        self._pw2_container = row_pw2_wrapper
        lay.addLayout(self._pw2_container)
        for i in range(self._pw2_container.count()):
            item = self._pw2_container.itemAt(i)
            w = item.layout() if isinstance(item, QHBoxLayout) else item.widget()
            if w:
                w.setEnabled(False)
        self._pw2.hide(); self._pw2_eye.hide()

        # ── 2FA code (6 digits)
        self._totp = QLineEdit()
        self._totp.setPlaceholderText("2FA code (if enabled)")
        self._totp.setMaxLength(8)
        self._totp.hide()
        lay.addWidget(self._totp)

        # ── Key-file
        self._keyfile = QLineEdit()
        self._keyfile.setReadOnly(True)
        self._keyfile.setPlaceholderText("Key-file path (will prefill if found)")
        self._btn_key = QPushButton("Choose key-file…")
        self._btn_key.clicked.connect(self._pick_key)
        row = QHBoxLayout()
        row.addWidget(self._keyfile, 1)
        row.addWidget(self._btn_key, 0)
        lay.addLayout(row)

        # Prefill du keyfile selon username (si déjà existant)
        self._on_username_changed(self._user.text())

        # ── Actions
        self._toggle = QPushButton("Create new account")
        self._toggle.clicked.connect(self._toggle_mode)
        self._ok = QPushButton("Continue")
        self._ok.clicked.connect(self._ok_pressed)
        row2 = QHBoxLayout()
        row2.addWidget(self._toggle)
        row2.addWidget(self._ok)
        lay.addLayout(row2)

        # Confort visuel
        for w in (self._user, self._pw, self._pw2, self._keyfile, self._btn_key, self._toggle, self._ok):
            w.setMinimumHeight(36)

    # ──────────────────────────────────────────────────────────────
    # Rate limit — stockage & helpers
    # ──────────────────────────────────────────────────────────────
    def _attempts_path(self) -> pathlib.Path:
        state_dir = storage_root() / "state"
        state_dir.mkdir(parents=True, exist_ok=True)
        return state_dir / "login_attempts.json"

    def _load_attempts(self) -> dict:
        p = self._attempts_path()
        if not p.exists():
            return {"users": {}}
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return {"users": {}}

    def _save_attempts(self, db: dict):
        p = self._attempts_path()
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(db, ensure_ascii=False, indent=2), encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except Exception:
            pass
        os.replace(tmp, p)

    def _user_rec(self, uname: str) -> dict:
        db = self._load_attempts()
        rec = db["users"].get(uname) or {"fails": [], "lock_until": 0}
        # prune vieux fails
        now = time.time()
        rec["fails"] = [t for t in rec.get("fails", []) if now - float(t) <= self._window_secs]
        db["users"][uname] = rec
        self._save_attempts(db)
        return rec

    def _set_user_rec(self, uname: str, rec: dict):
        db = self._load_attempts()
        db["users"][uname] = rec
        self._save_attempts(db)

    def _get_remaining_lock(self, uname: str) -> int:
        rec = self._user_rec(uname)
        now = time.time()
        lock_until = float(rec.get("lock_until", 0))
        if lock_until > now:
            return int(lock_until - now)
        return 0

    def _register_fail(self, uname: str) -> int:
        """Enregistre un échec et retourne la durée de blocage restante (0 si pas de blocage)."""
        rec = self._user_rec(uname)
        now = time.time()
        rec["fails"].append(now)
        # prune
        rec["fails"] = [t for t in rec["fails"] if now - float(t) <= self._window_secs]

        if len(rec["fails"]) >= self._max_attempts:
            # Blocage total 10 minutes à partir de MAINTENANT
            rec["lock_until"] = now + self._window_secs
            rec["fails"] = []  # on remet à zéro après lock
            self._set_user_rec(uname, rec)
            return self._window_secs
        else:
            self._set_user_rec(uname, rec)
            # Peut déjà être sous lock d'une tentative précédente
            return self._get_remaining_lock(uname)

    def _register_success(self, uname: str):
        rec = self._user_rec(uname)
        rec["fails"] = []
        rec["lock_until"] = 0
        self._set_user_rec(uname, rec)

    def _enforce_lock_if_needed(self, uname: str) -> bool:
        """Si l’utilisateur est sous lock, affiche le compte à rebours et retourne True (pour interrompre)."""
        if not uname:
            return False
        remaining = self._get_remaining_lock(uname)
        if remaining > 0:
            dlg = _LockoutDialog(remaining, parent=self)
            dlg.exec()
            return True
        return False

    # ──────────────────────────────────────────────────────────────
    # Helpers UI
    # ──────────────────────────────────────────────────────────────
    def _on_username_changed(self, uname: str):
        uname = (uname or "").strip()
        # pré-remplir un key-file si le nom est connu
        try:
            p = default_keyfile_path(uname)
            if uname and p.exists():
                self._keyfile.setText(str(p))
            else:
                if not self._keyfile.isModified():
                    self._keyfile.setText("")
        except Exception:
            if not self._keyfile.isModified():
                self._keyfile.setText("")
        enabled = totp_enabled(uname) if uname else False
        self._totp.setVisible(bool(enabled))
        if not enabled:
            self._totp.clear() 

    def _pick_key(self):
        p, _ = QFileDialog.getOpenFileName(self, "Select key-file", "", "Key files (*.aegiskey);;All files (*)")
        if p:
            self._keyfile.setText(p)
            self._keyfile.setModified(True)

    def _make_password_row(self, placeholder: str, preset: str = ""):
        le = QLineEdit(preset)
        le.setEchoMode(QLineEdit.Password)
        le.setPlaceholderText(placeholder)

        eye = QToolButton()
        eye.setCheckable(True)
        eye.setText("👁")
        eye.setToolTip("Show password")
        eye.setCursor(Qt.PointingHandCursor)
        eye.setMinimumWidth(36)

        def _toggle(checked: bool):
            le.setEchoMode(QLineEdit.Normal if checked else QLineEdit.Password)
            eye.setText("🙈" if checked else "👁")
            eye.setToolTip("Hide password" if checked else "Show password")

        eye.toggled.connect(_toggle)

        row = QHBoxLayout()
        row.addWidget(le, 1)
        row.addWidget(eye, 0)
        return le, eye, row

    def _toggle_mode(self):
        self._mode_create = not self._mode_create
        if self._mode_create:
            self._toggle.setText("Use existing account")
            self._pw2.show(); self._pw2_eye.show()
            for i in range(self._pw2_container.count()):
                item = self._pw2_container.itemAt(i)
                lay = item.layout()
                if isinstance(lay, QHBoxLayout):
                    for j in range(lay.count()):
                        w = lay.itemAt(j).widget()
                        if w: w.setEnabled(True)
        else:
            self._toggle.setText("Create new account")
            self._pw2.hide(); self._pw2_eye.hide()
            for i in range(self._pw2_container.count()):
                item = self._pw2_container.itemAt(i)
                lay = item.layout()
                if isinstance(lay, QHBoxLayout):
                    for j in range(lay.count()):
                        w = lay.itemAt(j).widget()
                        if w: w.setEnabled(False)

    def _fail(self, title: str, msg: str, detail: str | None = None):
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Critical)
        box.setWindowTitle(title)
        box.setText(f"<b>{msg}</b>")
        if detail:
            box.setInformativeText(detail)
        box.exec()

    # ──────────────────────────────────────────────────────────────
    # Validation
    # ──────────────────────────────────────────────────────────────
    def _validate_username_format(self, uname: str) -> bool:
        if not USERNAME_RE.match(uname):
            QMessageBox.warning(
                self, "Invalid username",
                "Use 3–32 characters: letters, numbers, dot, underscore, or hyphen."
            )
            return False
        return True

    def _ensure_username_available(self, uname: str) -> bool:
        existing = set(list_users())
        if uname in existing:
            QMessageBox.warning(self, "Unavailable username", "This username already exists. Pick another one.")
            return False
        return True

    # ──────────────────────────────────────────────────────────────
    # Action
    # ──────────────────────────────────────────────────────────────
    def _ok_pressed(self):
        uname = (self._user.text() or "").strip()
        if not uname:
            QMessageBox.warning(self, "Missing username", "Please type your username.")
            return
        if not self._validate_username_format(uname):
            return

        # Avant toute vérification : si l’utilisateur est sous lock, bloquer immédiatement
        if self._enforce_lock_if_needed(uname):
            return

        pw = self._pw.text()

        # 2FA policy
        enabled = totp_enabled(uname)
        enforce_flag = totp_enforce(uname)
        require_code = bool(enabled and enforce_flag)

        if require_code:
            code = (self._totp.text() or "").strip()
            if not code:
                # Échec → compte comme tentative
                wait = self._register_fail(uname)
                if wait > 0:
                    _LockoutDialog(wait, parent=self).exec()
                else:
                    self._fail("2FA required", "Enter your 2FA code to continue.")
                return
            if not verify_totp_code(uname, code):
                wait = self._register_fail(uname)
                if wait > 0:
                    _LockoutDialog(wait, parent=self).exec()
                else:
                    self._fail("2FA failed", "Invalid or expired 2FA code.")
                return
        else:
            # 2FA non requis : si 2FA est activé mais non imposé et que l'utilisateur saisit un code,
            # on le vérifie ; sinon on ignore.
            if enabled:
                code = (self._totp.text() or "").strip()
                if code and not verify_totp_code(uname, code):
                    wait = self._register_fail(uname)
                    if wait > 0:
                        _LockoutDialog(wait, parent=self).exec()
                    else:
                        self._fail("2FA failed", "Invalid 2FA code.")
                    return
            else:
                # 2FA désactivé → on ignore totalement le champ, même s'il contient quelque chose
                self._totp.clear()

        if self._mode_create:
            # Création (pas de rate-limit ici)
            if len(pw) < 12:
                QMessageBox.warning(self, "Weak password", "Use at least 12 characters for your master password.")
                return
            if pw != self._pw2.text():
                QMessageBox.warning(self, "Mismatch", "Passwords do not match.")
                return
            if not self._ensure_username_available(uname):
                return

            # Key-file : crée dans le chemin par défaut s’il n’existe pas
            kpath = default_keyfile_path(uname)
            try:
                kpath.parent.mkdir(parents=True, exist_ok=True)
                if not kpath.exists():
                    keybytes = secrets.token_bytes(32)
                    kpath.write_bytes(keybytes)
                else:
                    keybytes = kpath.read_bytes()
            except Exception as ex:
                self._fail("Key-file error", "Unable to create/access the key-file.", str(ex))
                return

            try:
                create_user(uname, pw, keybytes)
            except Exception as ex:
                self._fail("Create failed", "User creation failed.", str(ex))
                return

            self._created_username = uname
            self._created_keyfile = str(kpath)
            QMessageBox.information(self, "Account created",
                                    f"Username: {uname}\nKey-file: {kpath}\nKeep it safe!")
            self.accept()

        else:
            # Login existant (rate-limit appliqué)
            try:
                ok = verify_user(uname, pw)
            except VerifyMismatchError:
                wait = self._register_fail(uname)
                if wait > 0:
                    _LockoutDialog(wait, parent=self).exec()
                else:
                    self._fail("Authentication failed",
                               "The password does not match the stored hash.",
                               "Re-enter your master password (check Caps Lock).")
                return
            except Exception as ex:
                # erreur technique → ne compte pas comme tentative
                self._fail("Authentication error", "An error occurred during verification.", str(ex))
                return

            if not ok:
                wait = self._register_fail(uname)
                if wait > 0:
                    _LockoutDialog(wait, parent=self).exec()
                else:
                    self._fail("Login failed", "Invalid master password.")
                return

            k = self._keyfile.text().strip()
            if not k:
                p = default_keyfile_path(uname)
                if p.exists():
                    k = str(p)
                else:
                    # pas de keyfile → on ne compte pas comme tentative
                    self._fail("Missing key-file", "Please choose your .aegiskey file.")
                    return

            # Succès → reset compteur & lock
            self._register_success(uname)
            self._created_username = uname
            self._created_keyfile = k
            self.accept()

    def login_info(self):
        if self.result() != QDialog.Accepted:
            return None
        user = self._created_username
        pw = self._pw.text()
        key = self._created_keyfile
        return (user, pw, key)
