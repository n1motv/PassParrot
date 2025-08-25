# src/PassParrot/app.py
from __future__ import annotations
import sys, time, pathlib
from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtCore import QTimer
from .auth import Session, read_keyfile
from .widgets.login_account import AccountLoginDialog
from .widgets.mainwindow import MainWindow
from .registry import get_theme
from importlib.resources import files
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QSplashScreen
from importlib.resources import as_file
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QIcon, QPixmap, QGuiApplication
from PySide6.QtWidgets import QSplashScreen
from importlib.resources import files, as_file
from .paths import storage_root
import secrets, pathlib


def run():
    app = QApplication(sys.argv)
    # Token IPC partagé (permet d'autoriser l'hôte natif)
    ipc_token = secrets.token_hex(32)
    # stocké côté app pour que l'hôte le lise (dans le répertoire de stockage)
    ipc_token_path = pathlib.Path(storage_root()) / "ipc_token"
    ipc_token_path.write_text(ipc_token, encoding="utf-8")

    # --- Icône & Splash (identique à ton code) ---
    def create_splash(app):
        try:
            logo_res = files("PassParrot.resources.icons").joinpath("logo.png")
            with as_file(logo_res) as logo_path:
                pm = QPixmap(str(logo_path))
                target = 260
                dpr = QGuiApplication.primaryScreen().devicePixelRatio()
                pm = pm.scaled(int(target*dpr), int(target*dpr), Qt.KeepAspectRatio, Qt.SmoothTransformation)
                pm.setDevicePixelRatio(dpr)

                splash = QSplashScreen(pm, Qt.SplashScreen | Qt.FramelessWindowHint)
                splash.setAttribute(Qt.WA_TranslucentBackground, True)
                splash.show()
                app.processEvents()
                app._splash = splash  # éviter GC
                app.setWindowIcon(QIcon(str(logo_path)))
                return splash
        except Exception:
            return None

    splash = create_splash(app)

    app.setApplicationName("PassParrot")
    try:
        qss_default = files("PassParrot.resources.themes").joinpath("dark.qss").read_text(encoding="utf-8")
        app.setStyleSheet(qss_default)
    except Exception:
        pass

    # ---------- Montrer le LOGIN et FAIRE DISPARAÎTRE LE SPLASH tout de suite ----------
    login = AccountLoginDialog()

    # On montre la fenêtre (non bloquante) pour pouvoir "finish" le splash dessus
    login.show()
    app.processEvents()

    # Fade-out + finish immédiat du splash (au lieu d'attendre la main window)
    if splash:
        try:
            from PySide6.QtCore import QPropertyAnimation
            anim = QPropertyAnimation(splash, b"windowOpacity")
            anim.setDuration(220)
            anim.setStartValue(1.0)
            anim.setEndValue(0.0)

            def _end():
                try:
                    splash.finish(login)   # rattache la fin au login déjà visible
                except Exception:
                    splash.hide()
                splash.deleteLater()
                setattr(app, "_splash", None)

            anim.finished.connect(_end)
            anim.start(QPropertyAnimation.DeleteWhenStopped)
            app._splash_anim = anim  # garder une ref
        except Exception:
            # fallback robuste
            splash.finish(login)
            splash.deleteLater()
            app._splash = None

    # Maintenant on peut bloquer
    if not login.exec():
        return

    info = login.login_info()
    if not info:
        return
    username, master, keyfile_path = info

    try:
        key_bytes = read_keyfile(pathlib.Path(keyfile_path))
    except Exception as ex:
        QMessageBox.critical(None, "Key-file error", str(ex))
        return

    sess = Session(username=username, master_password=master, keyfile_bytes=key_bytes)
    win = MainWindow(session=sess)
    app.installEventFilter(win)
    theme = get_theme(username)
    win.set_theme(theme)
    win.show()
    last = time.time()
    def reset(): nonlocal last; last = time.time()
    win.userActivity.connect(reset)

    def check_lock():
        mins = win.vault.settings.get("auto_lock_minutes", 5)
        if mins>0 and time.time()-last >= mins*60:
            win.lock_now()
    t = QTimer(); t.timeout.connect(check_lock); t.start(1000)

    def on_quit():
        try: sess.logout()
        except Exception: pass
    app.aboutToQuit.connect(on_quit)

    sys.exit(app.exec())
