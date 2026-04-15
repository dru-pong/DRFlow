"""
CurveFlow — gui/curve_editor.py
Interactive bezier curve editor with draggable control points.
Compact vertical layout for narrow window.
"""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton,
    QDoubleSpinBox, QSizePolicy,
)
from PySide6.QtCore import Qt, Signal, QPointF, QRectF
from PySide6.QtGui import (
    QPainter, QPen, QColor, QPainterPath, QBrush,
    QKeySequence, QShortcut,
)

from core.curve import CurvePreset


class CurveCanvas(QWidget):
    """The drawing surface for the bezier curve with draggable handles."""

    curve_changed = Signal()

    def __init__(self, preset: CurvePreset, parent=None):
        super().__init__(parent)
        self.preset = preset
        self.setMinimumSize(250, 250)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        self._dragging = None
        self._zoom = 1.0
        self._handle_radius = 7

    def set_preset(self, preset: CurvePreset):
        self.preset = preset
        self.curve_changed.emit()
        self.update()

    def heightForWidth(self, w):
        return w  # keep it square

    def hasHeightForWidth(self):
        return True

    # ── Coordinate mapping ───────────────────────────────────

    def _margins(self):
        return 8, 8, 8, 8

    def _graph_rect(self) -> QRectF:
        ml, mt, mr, mb = self._margins()
        # Force square graph area
        available_w = self.width() - ml - mr
        available_h = self.height() - mt - mb
        size = min(available_w, available_h)
        # Center the square in the available space
        x = ml + (available_w - size) / 2
        y = mt + (available_h - size) / 2
        return QRectF(x, y, size, size)

    def _to_screen(self, nx: float, ny: float) -> QPointF:
        r = self._graph_rect()
        z = self._zoom
        cx, cy = r.center().x(), r.center().y()
        sx = cx + (nx - 0.5) * r.width() / z
        sy = cy - (ny - 0.5) * r.height() / z
        return QPointF(sx, sy)

    def _from_screen(self, sx: float, sy: float) -> tuple:
        r = self._graph_rect()
        z = self._zoom
        cx, cy = r.center().x(), r.center().y()
        nx = (sx - cx) * z / r.width() + 0.5
        ny = -((sy - cy) * z / r.height()) + 0.5
        return nx, ny

    # ── Drawing ──────────────────────────────────────────────

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self._graph_rect()

        # Background
        p.fillRect(self.rect(), QColor(32, 32, 32))

        # Graph area
        p.fillRect(r.toRect(), QColor(38, 38, 38))

        # Grid
        p.setPen(QPen(QColor(55, 55, 55), 0.5))
        for i in range(5):
            t = i / 4.0
            pt = self._to_screen(t, 0)
            pb = self._to_screen(t, 1)
            p.drawLine(pt, pb)
            pl = self._to_screen(0, t)
            pr = self._to_screen(1, t)
            p.drawLine(pl, pr)

        # Diagonal reference
        p.setPen(QPen(QColor(70, 70, 70), 1, Qt.DashLine))
        p.drawLine(self._to_screen(0, 0), self._to_screen(1, 1))

        # Bezier curve
        samples = self.preset.sample(80)
        path = QPainterPath()
        for i, (sx, sy) in enumerate(samples):
            pt = self._to_screen(sx, sy)
            if i == 0:
                path.moveTo(pt)
            else:
                path.lineTo(pt)
        p.setPen(QPen(QColor(200, 160, 40), 2.5))
        p.drawPath(path)

        # Control points and handle lines
        p0 = self._to_screen(0, 0)
        p1 = self._to_screen(self.preset.hx1, self.preset.hy1)
        p2 = self._to_screen(self.preset.hx2, self.preset.hy2)
        p3 = self._to_screen(1, 1)

        # Handle lines
        p.setPen(QPen(QColor(120, 120, 120), 1))
        p.drawLine(p0, p1)
        p.drawLine(p3, p2)

        # Endpoint dots
        p.setBrush(QBrush(QColor(180, 180, 180)))
        p.setPen(Qt.NoPen)
        p.drawEllipse(p0, 4, 4)
        p.drawEllipse(p3, 4, 4)

        # Draggable handles
        hr = self._handle_radius
        p.setBrush(QBrush(QColor(100, 180, 255)))
        p.setPen(QPen(QColor(140, 200, 255), 1.5))
        p.drawEllipse(p1, hr, hr)
        p.setBrush(QBrush(QColor(255, 130, 80)))
        p.setPen(QPen(QColor(255, 160, 110), 1.5))
        p.drawEllipse(p2, hr, hr)

        # Axis labels
        p.setPen(QColor(100, 100, 100))
        font = p.font()
        font.setPixelSize(9)
        p.setFont(font)
        p.drawText(self._to_screen(0, -0.07).toPoint(), "0")
        p.drawText(self._to_screen(1, -0.07).toPoint(), "1")
        p.drawText(self._to_screen(-0.07, 0).toPoint(), "0")
        p.drawText(self._to_screen(-0.07, 1).toPoint(), "1")

        p.end()

    # ── Mouse interaction ────────────────────────────────────

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            pos = event.position()
            p1 = self._to_screen(self.preset.hx1, self.preset.hy1)
            p2 = self._to_screen(self.preset.hx2, self.preset.hy2)
            hr = self._handle_radius + 4

            if (pos - p1).manhattanLength() < hr * 2:
                self._dragging = "p1"
            elif (pos - p2).manhattanLength() < hr * 2:
                self._dragging = "p2"

    def mouseMoveEvent(self, event):
        if self._dragging:
            nx, ny = self._from_screen(event.position().x(), event.position().y())
            nx = max(0.0, min(1.0, nx))
            if self._dragging == "p1":
                self.preset.hx1 = round(nx, 4)
                self.preset.hy1 = round(ny, 4)
            elif self._dragging == "p2":
                self.preset.hx2 = round(nx, 4)
                self.preset.hy2 = round(ny, 4)
            self.curve_changed.emit()
            self.update()

    def mouseReleaseEvent(self, event):
        self._dragging = None

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if delta > 0:
            self._zoom = max(0.5, self._zoom - 0.1)
        else:
            self._zoom = min(3.0, self._zoom + 0.1)
        self.update()


class CurveEditorPanel(QWidget):
    """Full editor panel: canvas + numeric inputs + action buttons.
    Compact layout for narrow vertical window."""

    apply_requested = Signal(CurvePreset)
    save_to_library = Signal(CurvePreset)

    def __init__(self, preset: CurvePreset, parent=None):
        super().__init__(parent)
        self.preset = preset

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(3)

        # Canvas
        self.canvas = CurveCanvas(preset)
        self.canvas.curve_changed.connect(self._sync_spinboxes)
        layout.addWidget(self.canvas, 1)

        # Numeric handle inputs — two rows for narrow layout
        p1_row = QHBoxLayout()
        p1_row.setSpacing(2)
        p1_row.addWidget(QLabel("P1"))
        self._sp_hx1 = self._make_spin(preset.hx1, 0.0, 1.0)
        self._sp_hy1 = self._make_spin(preset.hy1, -2.0, 2.0)
        p1_row.addWidget(self._sp_hx1)
        p1_row.addWidget(self._sp_hy1)

        p2_row = QHBoxLayout()
        p2_row.setSpacing(2)
        p2_row.addWidget(QLabel("P2"))
        self._sp_hx2 = self._make_spin(preset.hx2, 0.0, 1.0)
        self._sp_hy2 = self._make_spin(preset.hy2, -2.0, 2.0)
        p2_row.addWidget(self._sp_hx2)
        p2_row.addWidget(self._sp_hy2)

        handle_row = QHBoxLayout()
        handle_row.setSpacing(6)
        handle_row.addLayout(p1_row)
        handle_row.addLayout(p2_row)
        layout.addLayout(handle_row)

        # Action buttons — grid layout 2x3 for narrow fit
        btn_grid = QGridLayout()
        btn_grid.setSpacing(3)

        self._btn_apply = QPushButton("Apply")
        self._btn_apply.setToolTip("Apply curve to selection (Ctrl+B)")
        self._btn_apply.clicked.connect(self._on_apply)
        btn_grid.addWidget(self._btn_apply, 0, 0, 1, 2)  # span 2 cols

        self._btn_flip = QPushButton("Flip")
        self._btn_flip.setToolTip("Reverse the curve direction")
        self._btn_flip.clicked.connect(self._on_flip)
        btn_grid.addWidget(self._btn_flip, 1, 0)

        self._btn_mirror_v = QPushButton("MirV")
        self._btn_mirror_v.setToolTip("Mirror vertically")
        self._btn_mirror_v.clicked.connect(self._on_mirror_v)
        btn_grid.addWidget(self._btn_mirror_v, 1, 1)

        self._btn_mirror_h = QPushButton("MirH")
        self._btn_mirror_h.setToolTip("Mirror horizontally")
        self._btn_mirror_h.clicked.connect(self._on_mirror_h)
        btn_grid.addWidget(self._btn_mirror_h, 1, 2)

        self._btn_save = QPushButton("+ Lib")
        self._btn_save.setToolTip("Save to preset library")
        self._btn_save.clicked.connect(self._on_save)
        btn_grid.addWidget(self._btn_save, 0, 2)

        layout.addLayout(btn_grid)

        # Ctrl+B shortcut
        shortcut = QShortcut(QKeySequence("Ctrl+B"), self)
        shortcut.activated.connect(self._on_apply)

        # Sync spinboxes → canvas
        self._sp_hx1.valueChanged.connect(self._on_spin_changed)
        self._sp_hy1.valueChanged.connect(self._on_spin_changed)
        self._sp_hx2.valueChanged.connect(self._on_spin_changed)
        self._sp_hy2.valueChanged.connect(self._on_spin_changed)

    def _make_spin(self, val, min_v, max_v):
        sp = QDoubleSpinBox()
        sp.setRange(min_v, max_v)
        sp.setSingleStep(0.01)
        sp.setDecimals(2)
        sp.setValue(val)
        sp.setFixedWidth(52)
        sp.setFocusPolicy(Qt.ClickFocus)
        # Clear focus when user presses Enter so keyboard goes back to Resolve
        sp.editingFinished.connect(lambda: sp.clearFocus())
        return sp

    def set_preset(self, preset: CurvePreset):
        self.preset = preset
        self.canvas.set_preset(preset)
        self._sync_spinboxes()

    def _sync_spinboxes(self):
        for sp in (self._sp_hx1, self._sp_hy1, self._sp_hx2, self._sp_hy2):
            sp.blockSignals(True)
        self._sp_hx1.setValue(self.preset.hx1)
        self._sp_hy1.setValue(self.preset.hy1)
        self._sp_hx2.setValue(self.preset.hx2)
        self._sp_hy2.setValue(self.preset.hy2)
        for sp in (self._sp_hx1, self._sp_hy1, self._sp_hx2, self._sp_hy2):
            sp.blockSignals(False)

    def _on_spin_changed(self):
        self.preset.hx1 = self._sp_hx1.value()
        self.preset.hy1 = self._sp_hy1.value()
        self.preset.hx2 = self._sp_hx2.value()
        self.preset.hy2 = self._sp_hy2.value()
        self.canvas.set_preset(self.preset)

    def _on_apply(self):
        self.apply_requested.emit(CurvePreset(
            self.preset.name,
            self.preset.hx1, self.preset.hy1,
            self.preset.hx2, self.preset.hy2,
        ))

    def _on_flip(self):
        flipped = self.preset.flipped()
        self.preset.hx1 = flipped.hx1
        self.preset.hy1 = flipped.hy1
        self.preset.hx2 = flipped.hx2
        self.preset.hy2 = flipped.hy2
        self.canvas.set_preset(self.preset)

    def _on_mirror_v(self):
        m = self.preset.mirrored_vertical()
        self.preset.hx1 = m.hx1
        self.preset.hy1 = m.hy1
        self.preset.hx2 = m.hx2
        self.preset.hy2 = m.hy2
        self.canvas.set_preset(self.preset)

    def _on_mirror_h(self):
        m = self.preset.mirrored_horizontal()
        self.preset.hx1 = m.hx1
        self.preset.hy1 = m.hy1
        self.preset.hx2 = m.hx2
        self.preset.hy2 = m.hy2
        self.canvas.set_preset(self.preset)

    def _on_save(self):
        self.save_to_library.emit(CurvePreset(
            self.preset.name,
            self.preset.hx1, self.preset.hy1,
            self.preset.hx2, self.preset.hy2,
        ))
