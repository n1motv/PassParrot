# src/PassParrot/widgets/audit_dialog.py
from __future__ import annotations
import json, csv, math, time, os
from PySide6.QtCore import Qt, QSize, QEvent   # <-- ajoute QEvent
from typing import Dict, Any, List
from urllib.parse import urlparse
from PySide6.QtWidgets import QAbstractItemView,QStyledItemDelegate
from PySide6.QtGui import QColor, QIcon, QAction
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QTableWidget,
    QTableWidgetItem, QPushButton, QFileDialog, QWidget, QProgressBar,
    QToolButton, QSizePolicy, QMessageBox, QStyle
)

ACCENT = "#4C6EF5"  # ta couleur
BG_BADGE = {
    "Critical": "#ff4d4f",
    "High":     "#fa8c16",
    "Medium":   "#faad14",
    "Low":      "#52c41a",
}

def _domain(u: str) -> str:
    if not u: return ""
    try:
        return urlparse(u).hostname or u
    except Exception:
        return u

def _class_string(classes: Dict[str, bool]) -> str:
    # joli mini-légende: aA0#
    return "".join([
        "a" if classes.get("lower") else "·",
        "A" if classes.get("upper") else "·",
        "0" if classes.get("digit") else "·",
        "#" if classes.get("symbol") else "·",
    ])

class _SeverityChip(QWidget):
    """Pill arrondie avec fond coloré et texte centré (Critical/High/Medium/Low)."""
    def __init__(self, sev: str, parent=None):
        super().__init__(parent)
        self.sev = (sev or "Low").title()
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

        # largeur calculée sur le texte (pas de stretch)
        fm = self.fontMetrics()
        self._pad_h = 10
        w = fm.horizontalAdvance(self.sev) + self._pad_h * 2
        self.setFixedHeight(max(fm.height() + 6, 20))
        self.setFixedWidth(max(56, w))

    def _color(self) -> QColor:
        return QColor(BG_BADGE.get(self.sev, "#52c41a"))

    def paintEvent(self, ev):
        from PySide6.QtGui import QPainter
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)

        r = self.rect()
        radius = r.height() / 2.0

        # fond arrondi
        p.setPen(Qt.NoPen)
        p.setBrush(self._color())
        p.drawRoundedRect(r, radius, radius)

        # texte
        p.setPen(Qt.white)
        p.drawText(r, Qt.AlignCenter, self.sev)
        p.end()

class _RiskPill(QWidget):
    """Barre de risque minimaliste (aucun texte), colorée par sévérité."""
    def __init__(self, score: int, severity: str, parent=None):
        super().__init__(parent)
        self.score = int(max(0, min(100, score)))
        self.severity = severity or "Low"
        self.setFixedHeight(10)
        self.setMinimumWidth(120)
        # Affiche le détail au survol (pas dans la barre)
        self.setToolTip(f"{self.score}/100 — {self.severity}")

    def _is_dark(self) -> bool:
        col = self.palette().color(self.backgroundRole())
        luma = 0.2126*col.red() + 0.7152*col.green() + 0.0722*col.blue()
        return luma < 128

    def _track_color(self) -> QColor:
        # piste très discrète
        return QColor(255, 255, 255, 45) if self._is_dark() else QColor(0, 0, 0, 30)

    def _fill_color(self) -> QColor:
        # même palette que les badges de sévérité
        m = {
            "Critical": QColor("#ff4d4f"),
            "High":     QColor("#fa8c16"),
            "Medium":   QColor("#faad14"),
            "Low":      QColor("#52c41a"),
        }
        return m.get(self.severity, QColor("#52c41a"))

    def paintEvent(self, ev):
        from PySide6.QtGui import QPainter
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)

        r = self.rect().adjusted(0, 0, -0, -0)
        radius = r.height() / 2.0

        # piste
        p.setPen(Qt.NoPen)
        p.setBrush(self._track_color())
        p.drawRoundedRect(r, radius, radius)

        # rempli (proportionnel au score)
        w = int(r.width() * (self.score / 100.0))
        if w > 0:
            fill_rect = r.adjusted(0, 0, -(r.width()-w), 0)
            p.setBrush(self._fill_color())
            p.drawRoundedRect(fill_rect, radius, radius)

        p.end()

class _CenterCell(QWidget):
    def __init__(self, child: QWidget, align_h=Qt.AlignLeft, parent=None):
        super().__init__(parent)
        self.setProperty("isWrapper", True)          # <—
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0,0,0,0)
        lay.setSpacing(0)
        lay.addWidget(child)
        lay.setAlignment(child, Qt.AlignVCenter | align_h)
        self.setStyleSheet("background: transparent;")

class AuditDialog(QDialog):
    """
    Affiche l'audit avancé avec un tableau stylé + filtres.
    - `audit` : dict retourné par Vault.audit (avec details, groups, meta)
    - `entries`: liste d'Entry (pour afficher title/username/url)
    """
    def __init__(self, audit: Dict[str, Any], entries: List[Any], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Security Audit")
        self.setMinimumSize(1154,654)
        self.audit = audit
        self.by_id = {getattr(e, "id", ""): e for e in entries}

        root = QVBoxLayout(self)
        root.setContentsMargins(14,14,14,14)
        root.setSpacing(10)

        # Header résumé + switch online
        top = QHBoxLayout(); top.setSpacing(8)
        weak_count   = len(audit.get("weak", []))
        reuse_groups = len(audit.get("groups", []))
        online = "on" if audit.get("meta", {}).get("online_breach_check", False) else "off"

        head = QLabel(f"🔍 <b>Weak:</b> {weak_count}  &nbsp;|&nbsp;  <b>Reuse groups:</b> {reuse_groups}  &nbsp;|&nbsp;  <b>Leaks check:</b> {online}")
        head.setStyleSheet("QLabel { font-size: 13px; }")

        self.search = QLineEdit(); self.search.setPlaceholderText("Rechercher (titre, user, domaine)…")
        self.search.textChanged.connect(self._refilter)

        top.addWidget(head, 0)
        top.addStretch(1)
        top.addWidget(self.search, 0)
        root.addLayout(top)

        # Filtres (chips)
        chips = QHBoxLayout(); chips.setSpacing(6)
        self._chips: Dict[str, QToolButton] = {}
        def chip(name: str):
            b = QToolButton()
            b.setText(name)
            b.setCheckable(True)
            b.setAutoRaise(True)
            self._chips[name] = b
            self._style_chip(b)              # <<< style explicite
            b.clicked.connect(self._refilter)
            chips.addWidget(b)

        for name in ("All", "Leaked", "Reused", "Weak", "Critical", "High", "Medium", "Low"):
            chip(name)
        self._chips["All"].setChecked(True)
        chips.addStretch(1)
        root.addLayout(chips)

        # Tableau
        self.table = QTableWidget(0, 10, self)
        from PySide6.QtWidgets import QHeaderView
        # 2 = Risk (pill), 3 = Severity (badge)
        self.table.setItemDelegateForColumn(2, _NoPaintDelegate(self.table))
        self.table.setItemDelegateForColumn(3, _NoPaintDelegate(self.table))

        hdr = self.table.horizontalHeader()
        hdr.setSortIndicatorShown(True)
        hdr.setSectionsClickable(True)
        hdr.setSectionResizeMode(QHeaderView.Interactive)  # l’utilisateur peut agrandir
        hdr.setMinimumSectionSize(80)
        hdr.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)

        # Quand l’indicateur de tri change → on s’assure que la largeur du header suffit
        hdr.sortIndicatorChanged.connect(lambda _sec, _order: self._ensure_headers_fit())

        self.table.setHorizontalHeaderLabels([
            "Title — Username", "Domain", "Risk", "Severity", "Leaked", "Reused",
            "Age (d)", "Len", "Classes", "Id"
        ])
        self.table.setSortingEnabled(True)
        self.table.setAlternatingRowColors(True)
        self._restyle_table()
        self.table.setStyleSheet(self.table.styleSheet() + """
            QTableView::item:!active:!selected {
                background-color: transparent;
            }
        """)
        # donne un peu d'air pour que la pill soit bien centrée
        self.table.verticalHeader().setDefaultSectionSize(36)

        # donne un peu d'air pour que la pill soit bien centrée
        self.table.verticalHeader().setDefaultSectionSize(36)
        self.table.itemSelectionChanged.connect(self._sync_selection_styles)
        self.table.setColumnHidden(9, True)   # cache Id
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setStretchLastSection(False)
        self.table.horizontalHeader().setDefaultSectionSize(150)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.itemDoubleClicked.connect(lambda *_: self._open_entry())
        self.table.setShowGrid(False)
        root.addWidget(self.table, 1)
        # désactive la peinture Qt sur toutes les colonnes à widgets
        for col in (2, 3, 4, 5, 6, 7, 8):
            self.table.setItemDelegateForColumn(col, _NoPaintDelegate(self.table))

        self.table.setFocusPolicy(Qt.NoFocus)  # pas de focus-rect coloré

        # Boutons bas
        row = QHBoxLayout()
        self.btn_export_json = QPushButton("Export JSON…"); self.btn_export_json.clicked.connect(self._export_json)
        self.btn_export_csv  = QPushButton("Export CSV…");  self.btn_export_csv.clicked.connect(self._export_csv)
        self.btn_open        = QPushButton("Ouvrir l’entrée"); self.btn_open.clicked.connect(self._open_entry)
        self.btn_close       = QPushButton("Fermer"); self.btn_close.clicked.connect(self.accept)
        for b in (self.btn_export_json, self.btn_export_csv, self.btn_open):
            b.setCursor(Qt.PointingHandCursor)
        row.addWidget(self.btn_export_json)
        row.addWidget(self.btn_export_csv)
        row.addStretch(1)
        row.addWidget(self.btn_open)
        row.addWidget(self.btn_close)
        root.addLayout(row)

        self._populate()

    # ——— helpers ———
    def _is_dark(self) -> bool:
        col = self.palette().color(self.backgroundRole())
        luma = 0.2126*col.red() + 0.7152*col.green() + 0.0722*col.blue()
        return luma < 128
    
    def _apply_row_selection_style(self, row: int, selected: bool):
        bg = "rgba(128,128,128,64)" if selected else "transparent"
        for c in range(self.table.columnCount()):
            w = self.table.cellWidget(row, c)
            if w and bool(w.property("isWrapper")):      # <— wrappers only
                w.setStyleSheet(f"background: {bg}; border-radius: 6px;")

    def _restyle_table(self):
        # gris transparent pour le fond de sélection (identique light/dark)
        sel_bg = "rgba(128,128,128,64)"
        # texte de sélection : foncé en light, clair en dark
        sel_text = "#0B1220" if not self._is_dark() else "#E9EDF7"

        self.table.setStyleSheet(f"""
            QTableWidget {{
                outline: 0;
            }}
            /* Texte + fond lors de la sélection des items "classiques" */
            QTableWidget::item:selected {{
                background-color: {sel_bg};
                color: {sel_text};
            }}
            /* Header avec place pour la flèche de tri */
            QHeaderView::section {{
                background: rgba(0,0,0,0.05);
                padding-left: 8px; padding-right: 22px;
                padding-top: 6px; padding-bottom: 6px;
                border: 0; font-weight: 600;
            }}
            QHeaderView::up-arrow, QHeaderView::down-arrow {{
                width: 10px; height: 10px; padding-right: 4px;
            }}
            QTableWidget::item {{
            background: transparent;
        }}

        QTableWidget::item:selected {{
            background: rgba(128,128,128,64);  /* gris clair semi-transparent */
        }}

        """)
        # Hauteur de ligne pour bien centrer la pill
        self.table.verticalHeader().setDefaultSectionSize(36)

    def _sync_selection_styles(self):
        # met à jour toutes les lignes (simple et robuste)
        for row in range(self.table.rowCount()):
            selected = any(
                (self.table.item(row, c) and self.table.item(row, c).isSelected())
                for c in range(self.table.columnCount())
            )
            self._apply_row_selection_style(row, selected)
    def event(self, e):
        if e.type() == QEvent.PaletteChange:
            # restyle les chips ET la table lorsqu’on passe dark <-> light
            self._style_all_chips()
            self._restyle_table()
            self._sync_selection_styles()
        return super().event(e)


    def _header_text_width(self, i: int) -> int:
        hdr = self.table.horizontalHeader()
        item = self.table.horizontalHeaderItem(i)
        if not item:
            return 0
        fm = hdr.fontMetrics()
        # 8px gauche + 22px droite (comme dans le QSS) + marge flèche (~12)
        return fm.horizontalAdvance(item.text()) + 8 + 22 + 12

    def _ensure_headers_fit(self):
        """Ajuste la largeur des sections pour éviter que le texte soit rogné par la flèche."""
        hdr = self.table.horizontalHeader()
        for i in range(self.table.columnCount()):
            need = max(self._header_text_width(i), hdr.sectionSizeHint(i), hdr.minimumSectionSize())
            # n’écrase pas les colonnes que l’utilisateur a volontairement agrandies
            if need > hdr.sectionSize(i):
                hdr.resizeSection(i, need)

    def _label_for(self, eid: str) -> str:
        e = self.by_id.get(eid)
        if not e: return eid
        title = (getattr(e, "title", "") or "").strip()
        user  = (getattr(e, "username", "") or "").strip()
        url   = (getattr(e, "url", "") or "").strip()
        base = title or _domain(url) or "(untitled)"
        return f"{base} — {user}" if user else base

    def _rows_source(self) -> List[Dict[str, Any]]:
        rows = []
        details = self.audit.get("details", {})
        for eid, d in details.items():
            e = self.by_id.get(eid)
            dom = _domain(getattr(e, "url", "") or "") if e else ""
            leaked = d.get("pwned")
            leak_cnt = leaked.get("count", 0) if isinstance(leaked, dict) and leaked.get("leaked") else 0
            reused_with = d.get("reused_with", []) or []
            rows.append({
                "id": eid,
                "label": self._label_for(eid),
                "domain": dom,
                "risk": int(d.get("risk", {}).get("score", 0)),
                "sev":  d.get("risk", {}).get("severity", "Low"),
                "leaked": leak_cnt,
                "reused": len(reused_with),
                "age": int(d.get("age_days", 0)),
                "length": int(d.get("length", 0)),
                "classes": _class_string(d.get("classes", {})),
            })
        return rows

    def _populate(self):
        self._all_rows = self._rows_source()
        self._refilter()
    def _chip_palette(self):
        dark = self._is_dark()
        if dark:
            return {
                "text": "#E9EDF7",
                "text_disabled": "rgba(255,255,255,0.55)",
                "bg": "rgba(255,255,255,0.06)",
                "bg_hover": "rgba(255,255,255,0.10)",
                "bg_disabled": "rgba(255,255,255,0.04)",
                "bd": "rgba(255,255,255,0.16)",
                "bd_hover": "rgba(255,255,255,0.28)",
                "bd_disabled": "rgba(255,255,255,0.10)",
            }
        else:
            return {
                "text": "#0B1220",
                "text_disabled": "rgba(0,0,0,0.45)",
                "bg": "rgba(0,0,0,0.04)",
                "bg_hover": "rgba(0,0,0,0.06)",
                "bg_disabled": "rgba(0,0,0,0.03)",
                "bd": "rgba(0,0,0,0.18)",
                "bd_hover": "rgba(0,0,0,0.28)",
                "bd_disabled": "rgba(0,0,0,0.10)",
            }

    def _style_chip(self, b: QToolButton):
        c = self._chip_palette()
        b.setObjectName("AuditChip")
        b.setStyleSheet(f"""
            QToolButton#AuditChip {{
                padding: 4px 12px;
                border-radius: 12px;
                border: 1px solid {c['bd']};
                background: {c['bg']};
                color: {c['text']};
            }}
            QToolButton#AuditChip:hover {{
                border-color: {c['bd_hover']};
                background: {c['bg_hover']};
                color: {c['text']};
            }}
            QToolButton#AuditChip:checked {{
                background: {ACCENT};
                border-color: {ACCENT};
                color: white;
            }}
            QToolButton#AuditChip:disabled {{
                background: {c['bg_disabled']};
                border-color: {c['bd_disabled']};
                color: {c['text_disabled']};
            }}
        """)

    def _style_all_chips(self):
        for b in getattr(self, "_chips", {}).values():
            self._style_chip(b)

    def _pass_filters(self, r: Dict[str, Any]) -> bool:
        # chips
        active = [k for k, b in self._chips.items() if b.isChecked()]
        if "All" in active and len(active) == 1:
            pass_chip = True
        else:
            pass_chip = True
            if "Leaked" in active and r["leaked"] <= 0: pass_chip = False
            if "Reused" in active and r["reused"] <= 0: pass_chip = False
            if "Weak"   in active and r["length"] >= 12 and r["risk"] >= 60: pass_chip = False
            for sev in ("Critical","High","Medium","Low"):
                if sev in active and r["sev"] != sev:
                    # si l’un des sev est coché, on exige un match (on rend ça inclusif si plusieurs sev)
                    # simplif : si AU MOINS un sev est coché, on doit matcher au moins un sev
                    if any(s in active for s in ("Critical","High","Medium","Low")):
                        pass_chip = pass_chip and (r["sev"] in [s for s in ("Critical","High","Medium","Low") if s in active])
                        break

        if not pass_chip:
            return False

        # recherche
        q = (self.search.text() or "").strip().lower()
        if not q:
            return True
        hay = f"{r['label']} {r['domain']}".lower()
        return q in hay

    def _refilter(self):
        rows = [r for r in self._all_rows if self._pass_filters(r)]
        self.table.setRowCount(0)
        self.table.setSortingEnabled(False)
        for r in rows:
            row = self.table.rowCount()
            self.table.insertRow(row)

            # 0 Title — Username
            item0 = QTableWidgetItem(r["label"])
            self.table.setItem(row, 0, item0)

            # 1 Domain
            self.table.setItem(row, 1, QTableWidgetItem(r["domain"]))

            # 2 Risk — barre centrée verticalement
            pill = _RiskPill(r["risk"], r["sev"])
            cell = _CenterCell(pill, align_h=Qt.AlignLeft)   # ou AlignHCenter si tu préfères
            self.table.setCellWidget(row, 2, cell)

            it_sort = QTableWidgetItem("")
            it_sort.setData(Qt.UserRole, r["risk"])
            self.table.setItem(row, 2, it_sort)

            # 3 Severity — chip arrondi centré
            chip = _SeverityChip(r["sev"])
            wrap_badge = _CenterCell(chip, align_h=Qt.AlignHCenter)
            self.table.setCellWidget(row, 3, wrap_badge)

            # item muet pour le tri (Critical < High < Medium < Low)
            sev_rank = {"Critical":0, "High":1, "Medium":2, "Low":3}.get(r["sev"], 9)
            it_sev_sort = QTableWidgetItem("")
            it_sev_sort.setData(Qt.UserRole, sev_rank)
            self.table.setItem(row, 3, it_sev_sort)


            # 4 Leaked
            self.table.setCellWidget(row, 4, self._num_cell(r["leaked"], Qt.AlignCenter))
            self._set_sort_key(row, 4, r["leaked"])

            # 5 Reused
            self.table.setCellWidget(row, 5, self._num_cell(r["reused"], Qt.AlignCenter))
            self._set_sort_key(row, 5, r["reused"])

            # 6 Age (d)
            self.table.setCellWidget(row, 6, self._num_cell(r["age"], Qt.AlignCenter))
            self._set_sort_key(row, 6, r["age"])

            # 7 Len
            self.table.setCellWidget(row, 7, self._num_cell(r["length"], Qt.AlignCenter))
            self._set_sort_key(row, 7, r["length"])

            # 8 Classes
            lbl_cls = QLabel(r["classes"])
            lbl_cls.setAlignment(Qt.AlignCenter)
            lbl_cls.setStyleSheet("background: transparent;")
            self.table.setCellWidget(row, 8, _CenterCell(lbl_cls, align_h=Qt.AlignHCenter))
            self._set_sort_key(row, 8, r["classes"])


            # 9 Id (hidden)
            self.table.setItem(row, 9, QTableWidgetItem(r["id"]))

        self.table.resizeColumnsToContents()
        self.table.setSortingEnabled(True)
        self._ensure_headers_fit()
        self._sync_selection_styles()
        self.table.viewport().update()


    # ——— actions ———
    def _current_eid(self) -> str | None:
        r = self.table.currentRow()
        if r < 0: return None
        it = self.table.item(r, 9)
        return it.text() if it else None

    def _open_entry(self):
        eid = self._current_eid()
        if not eid:
            QMessageBox.information(self, "Open", "Sélectionne une entrée.")
            return
        try:
            from .entry_details import EntryDetailsDialog
        except Exception:
            QMessageBox.information(self, "Open", f"Id: {eid}")
            return
        e = self.by_id.get(eid)
        if not e:
            QMessageBox.information(self, "Open", "Entrée introuvable.")
            return
        dlg = EntryDetailsDialog(entry=e, parent=self)
        dlg.exec()

    def _export_json(self):
        p, _ = QFileDialog.getSaveFileName(self, "Export audit (JSON)", "audit.json", "JSON files (*.json)")
        if not p: return
        try:
            with open(p, "w", encoding="utf-8") as f:
                json.dump(self.audit, f, ensure_ascii=False, indent=2)
        except Exception as ex:
            QMessageBox.critical(self, "Export", str(ex))

    def _export_csv(self):
        p, _ = QFileDialog.getSaveFileName(self, "Export audit (CSV)", "audit.csv", "CSV files (*.csv)")
        if not p: return
        # plat : une ligne par entrée
        headers = ["id","title_user","domain","risk","severity","leaked_count","reused_count","age_days","length","classes"]
        try:
            with open(p, "w", encoding="utf-8", newline="") as f:
                w = csv.writer(f)
                w.writerow(headers)
                for r in self._all_rows:
                    w.writerow([
                        r["id"], r["label"], r["domain"], r["risk"], r["sev"],
                        r["leaked"], r["reused"], r["age"], r["length"], r["classes"]
                    ])
        except Exception as ex:
            QMessageBox.critical(self, "Export", str(ex))
    def _num_cell(self, val: int, align=Qt.AlignCenter) -> QWidget:
        lbl = QLabel(str(val))
        lbl.setAlignment(align | Qt.AlignVCenter)
        lbl.setStyleSheet("background: transparent;")
        return _CenterCell(lbl, align_h=Qt.AlignHCenter if align==Qt.AlignCenter else Qt.AlignRight)

    def _set_sort_key(self, row: int, col: int, key):
        it = QTableWidgetItem("")               # “muet” : rien n’est peint
        it.setData(Qt.UserRole, key)            # clé de tri
        it.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
        self.table.setItem(row, col, it)


class _NoPaintDelegate(QStyledItemDelegate):
    def paint(self, painter, option, index):
        # Ne peint rien : on gère l’UI avec des widgets (badge, pill, wrappers)
        return