# src/PassParrot/widgets/entry_details.py
from __future__ import annotations
import os, io, tempfile, mimetypes, pathlib
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QTextEdit, QListWidget,
    QListWidgetItem, QPushButton, QFileDialog, QMessageBox, QGroupBox, QStackedWidget
)
from PySide6.QtCore import Qt, QByteArray, QBuffer, QIODevice, QUrl
from PySide6.QtGui import QPixmap, QImage

# QtPdf (optionnel)
try:
    from PySide6.QtPdf import QPdfDocument
    from PySide6.QtPdfWidgets import QPdfView
    HAVE_QTPDF = True
except Exception:
    HAVE_QTPDF = False
    QPdfDocument = None
    QPdfView = None

# QtMultimedia (optionnel) pour miniature vidéo
try:
    from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput, QVideoSink
    HAVE_QTMULTI = True
except Exception:
    HAVE_QTMULTI = False
    QMediaPlayer = None
    QAudioOutput = None
    QVideoSink = None

from ..model import Entry, Attachment
from ..clipboard import copy_then_clear


class EntryDetailsDialog(QDialog):
    def __init__(self, entry: Entry, parent=None):
        super().__init__(parent=parent)
        self.setWindowTitle("Détails")
        self._e = entry

        # ressources pour la preview vidéo (à garder en vie)
        self._video_player = None
        self._video_sink = None
        self._video_audio = None
        self._video_temp_path = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(10)

        # Titre + actions rapides
        header = QHBoxLayout()
        title = QLabel(self._e.title or "(sans titre)")
        title.setStyleSheet("font-weight:600; font-size:14px;")
        header.addWidget(title); header.addStretch(1)

        btn_copy_user = QPushButton("Copier utilisateur")
        btn_copy_user.clicked.connect(lambda: copy_then_clear(self._e.username or "", 25))
        btn_copy_pwd = QPushButton("Copier mot de passe")
        btn_copy_pwd.clicked.connect(lambda: copy_then_clear(self._e.password or "", 25))
        header.addWidget(btn_copy_user); header.addWidget(btn_copy_pwd)
        lay.addLayout(header)

        # Username / URL (readonly)
        self._user = QLineEdit(self._e.username or ""); self._user.setReadOnly(True)
        self._url  = QLineEdit(self._e.url or "");     self._url.setReadOnly(True)
        self._user.setPlaceholderText("Nom d’utilisateur")
        self._url.setPlaceholderText("URL")
        lay.addWidget(self._user); lay.addWidget(self._url)

        # Notes
        lay.addWidget(QLabel("Notes :"))
        self._notes = QTextEdit(self._e.notes or ""); self._notes.setReadOnly(True)
        lay.addWidget(self._notes)

        # Pièces jointes
        lay.addWidget(QLabel("Pièces jointes :"))
        self._att = QListWidget()
        lay.addWidget(self._att)
        for a in self._e.attachments:
            size_approx = (len(a.content_b64) // 4) * 3
            it = QListWidgetItem(f"{a.filename}  —  {size_approx} octets")
            it.setData(Qt.UserRole, a)
            self._att.addItem(it)

        # ── Aperçu
        gb_prev = QGroupBox("Aperçu")
        prev_lay = QVBoxLayout(gb_prev)
        prev_lay.setContentsMargins(8, 8, 8, 8)
        self._preview_stack = QStackedWidget()
        prev_lay.addWidget(self._preview_stack)

        # Image preview
        self._img_label = QLabel("Aucun aperçu")
        self._img_label.setAlignment(Qt.AlignCenter)
        self._img_label.setMinimumSize(320, 220)
        self._img_label.setStyleSheet("QLabel { border:1px solid rgba(0,0,0,0.18); }")
        self._preview_stack.addWidget(self._img_label)   # index 0

        # PDF preview (si QtPdf dispo) sinon label fallback
        if HAVE_QTPDF:
            self._pdf_doc = QPdfDocument(self)
            self._pdf_view = QPdfView(self)
            try:
                # FitInView pour garder un mini-aperçu lisible
                self._pdf_view.setZoomMode(QPdfView.ZoomMode.FitInView)
            except Exception:
                pass
            self._pdf_view.setDocument(self._pdf_doc)
            self._preview_stack.addWidget(self._pdf_view)  # index 1
        else:
            self._pdf_fallback = QLabel("PDF — aperçu indisponible (QtPdf manquant)")
            self._pdf_fallback.setAlignment(Qt.AlignCenter)
            self._pdf_fallback.setMinimumSize(320, 220)
            self._pdf_fallback.setStyleSheet("QLabel { border:1px solid rgba(0,0,0,0.18); }")
            self._preview_stack.addWidget(self._pdf_fallback)  # index 1

        # Video preview (miniature ou fallback)
        self._video_label = QLabel("Vidéo — génération de miniature…")
        self._video_label.setAlignment(Qt.AlignCenter)
        self._video_label.setMinimumSize(320, 220)
        self._video_label.setStyleSheet("QLabel { border:1px solid rgba(0,0,0,0.18); }")
        self._preview_stack.addWidget(self._video_label)  # index 2

        lay.addWidget(gb_prev)

        # Boutons d’export
        row = QHBoxLayout()
        self._btn_save = QPushButton("Enregistrer la sélection…"); self._btn_save.clicked.connect(self._save_selected)
        self._btn_save_all = QPushButton("Tout enregistrer…");     self._btn_save_all.clicked.connect(self._save_all)
        row.addWidget(self._btn_save); row.addWidget(self._btn_save_all); row.addStretch(1)
        lay.addLayout(row)

        close = QPushButton("Fermer"); close.clicked.connect(self.accept)
        lay.addWidget(close, alignment=Qt.AlignRight)

        # État des boutons si aucune PJ
        if self._att.count() == 0:
            self._btn_save.setEnabled(False); self._btn_save_all.setEnabled(False)

        # Connexions pour l’aperçu
        self._att.itemSelectionChanged.connect(self._update_preview)
        self._att.itemDoubleClicked.connect(self._save_selected)

        # Sélectionne la première PJ si dispo pour prévisualiser
        if self._att.count() > 0:
            self._att.setCurrentRow(0)
            self._update_preview()

    # ──────────────────────────────────────────────────────────────
    # Export
    # ──────────────────────────────────────────────────────────────
    def _save_selected(self, *args):
        it = self._att.currentItem()
        if not it: return
        a: Attachment = it.data(Qt.UserRole)
        path, _ = QFileDialog.getSaveFileName(self, "Enregistrer la pièce jointe", a.filename, "Tous les fichiers (*)")
        if not path: return
        try:
            data = a.to_bytes()
            with open(path, "wb") as f: f.write(data)
            QMessageBox.information(self, "Enregistré", f"Pièce jointe sauvegardée :\n{path}")
        except Exception as ex:
            QMessageBox.critical(self, "Erreur", str(ex))

    def _save_all(self):
        if self._att.count() == 0: return
        folder = QFileDialog.getExistingDirectory(self, "Choisir un dossier")
        if not folder: return
        ok, errors = 0, 0
        for i in range(self._att.count()):
            it = self._att.item(i)
            a: Attachment = it.data(Qt.UserRole)
            try:
                with open(os.path.join(folder, a.filename), "wb") as f:
                    f.write(a.to_bytes())
                ok += 1
            except Exception:
                errors += 1
        QMessageBox.information(self, "Export terminé", f"{ok} fichier(s) enregistré(s), {errors} erreur(s).")

    # ──────────────────────────────────────────────────────────────
    # Aperçu
    # ──────────────────────────────────────────────────────────────
    def _update_preview(self):
        # Nettoie éventuelles ressources vidéo précédentes
        self._cleanup_video_preview()

        it = self._att.currentItem()
        if not it:
            self._img_label.setText("Aucune pièce jointe")
            self._img_label.setPixmap(QPixmap())
            self._preview_stack.setCurrentIndex(0)
            return

        a: Attachment = it.data(Qt.UserRole)
        filename = a.filename or "fichier"
        ext = pathlib.Path(filename).suffix.lower()
        data = a.to_bytes() if hasattr(a, "to_bytes") else b""

        # Types d'images connus
        img_exts = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".tiff"}
        pdf_exts = {".pdf"}
        vid_exts = {".mp4", ".mkv", ".avi", ".mov", ".wmv", ".webm", ".m4v"}

        if ext in img_exts:
            self._show_image_preview(data)
        elif ext in pdf_exts:
            self._show_pdf_preview(data, filename)
        elif ext in vid_exts:
            self._show_video_thumbnail(data, filename, ext)
        else:
            # Tente de deviner via mimetypes
            mt, _ = mimetypes.guess_type(filename)
            if mt and mt.startswith("image/"):
                self._show_image_preview(data)
            elif mt == "application/pdf":
                self._show_pdf_preview(data, filename)
            elif mt and mt.startswith("video/"):
                self._show_video_thumbnail(data, filename, ext)
            else:
                # Fallback
                self._img_label.setText(f"Aperçu indisponible pour : {filename}")
                self._img_label.setPixmap(QPixmap())
                self._preview_stack.setCurrentIndex(0)

    def _show_image_preview(self, raw: bytes):
        pm = QPixmap()
        if not pm.loadFromData(raw):
            self._img_label.setText("Impossible de charger l’image")
            self._img_label.setPixmap(QPixmap())
            self._preview_stack.setCurrentIndex(0)
            return
        # Ajuste à la taille du label
        target = pm.scaled(self._img_label.width(), self._img_label.height(),
                           Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self._img_label.setPixmap(target)
        self._img_label.setText("")
        self._preview_stack.setCurrentIndex(0)

    def _show_pdf_preview(self, raw: bytes, filename: str):
        if HAVE_QTPDF:
            # Charge depuis mémoire via QBuffer
            ba = QByteArray(raw)
            buf = QBuffer(ba)
            buf.open(QIODevice.ReadOnly)
            self._pdf_doc.load(buf)
            try:
                # Aller à la page 0 pour un aperçu immédiat
                if hasattr(self._pdf_doc, "pageCount") and self._pdf_doc.pageCount() > 0:
                    if hasattr(self._pdf_view, "setPageMode"):
                        # pas indispensable, mais garde un rendu compact
                        pass
                self._preview_stack.setCurrentIndex(1)
            except Exception:
                self._pdf_view.update()
                self._preview_stack.setCurrentIndex(1)
        else:
            self._pdf_fallback.setText(f"PDF : aperçu indisponible (QtPdf manquant)\n{filename}")
            self._preview_stack.setCurrentIndex(1)

    def _show_video_thumbnail(self, raw: bytes, filename: str, ext: str):
        # Si QtMultimedia n’est pas dispo → fallback simple
        if not HAVE_QTMULTI:
            self._video_label.setText(f"🎬 {filename}\n(Aperçu vidéo indisponible)")
            self._video_label.setPixmap(QPixmap())
            self._preview_stack.setCurrentIndex(2)
            return

        # Écrit dans un fichier temporaire pour que QMediaPlayer puisse le lire
        try:
            suffix = ext if ext else ".mp4"
            fd, tmp_path = tempfile.mkstemp(prefix="ap2_preview_", suffix=suffix)
            os.close(fd)
            with open(tmp_path, "wb") as f:
                f.write(raw)
            self._video_temp_path = tmp_path
        except Exception:
            self._video_label.setText(f"🎬 {filename}\n(Échec écriture temporaire)")
            self._video_label.setPixmap(QPixmap())
            self._preview_stack.setCurrentIndex(2)
            return

        # Configure le player + sink pour capter la première frame
        self._video_player = QMediaPlayer(self)
        self._video_audio = QAudioOutput(self)  # nécessaire pour que certains backends démarrent
        self._video_player.setAudioOutput(self._video_audio)
        self._video_sink = QVideoSink(self)
        self._video_player.setVideoSink(self._video_sink)

        def on_frame(frame):
            try:
                img: QImage = frame.toImage()
                if img.isNull():
                    return
                pm = QPixmap.fromImage(img)
                target = pm.scaled(self._video_label.width(), self._video_label.height(),
                                   Qt.KeepAspectRatio, Qt.SmoothTransformation)
                self._video_label.setPixmap(target)
                self._video_label.setText("")
                # Stoppe le player, on a notre miniature
                self._video_player.stop()
            except Exception:
                pass

        self._video_sink.videoFrameChanged.connect(on_frame)

        # Lance la lecture (quelques ms suffisent pour recevoir une frame)
        self._video_player.setSource(QUrl.fromLocalFile(self._video_temp_path))
        self._video_player.setPosition(0)
        self._video_player.play()

        self._preview_stack.setCurrentIndex(2)

    def _cleanup_video_preview(self):
        # Stoppe et nettoie les ressources + fichier temp
        try:
            if self._video_player:
                self._video_player.stop()
        except Exception:
            pass
        self._video_player = None
        self._video_sink = None
        self._video_audio = None
        if self._video_temp_path and os.path.exists(self._video_temp_path):
            try:
                os.unlink(self._video_temp_path)
            except Exception:
                pass
        self._video_temp_path = None

    def closeEvent(self, ev):
        self._cleanup_video_preview()
        return super().closeEvent(ev)
