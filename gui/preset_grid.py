"""
CurveFlow — gui/preset_grid.py
Displays a configurable NxM grid of curve preset thumbnails.
Default layout optimized for narrow vertical window (2 columns).
"""

from PySide6.QtWidgets import (
    QWidget, QGridLayout, QVBoxLayout, QHBoxLayout, QLabel,
    QComboBox, QPushButton, QMenu, QInputDialog, QSizePolicy,
    QScrollArea,
)
from PySide6.QtCore import Qt, Signal, QSize, QMimeData
from PySide6.QtGui import QPainter, QPen, QColor, QPainterPath, QDrag

from core.preset_library import PresetLibrary
from core.curve import CurvePreset


class CurveThumbnail(QWidget):
    """A small widget that draws a bezier curve preview."""

    clicked = Signal()
    drag_started = Signal()

    def __init__(self, preset: CurvePreset, parent=None):
        super().__init__(parent)
        self.preset = preset
        self.setMinimumSize(50, 44)
        self.setFixedHeight(56)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(preset.name)
        self._hover = False
        self._drag_start = None

    def set_preset(self, preset: CurvePreset):
        self.preset = preset
        self.setToolTip(preset.name)
        self.update()

    def enterEvent(self, event):
        self._hover = True
        self.update()

    def leaveEvent(self, event):
        self._hover = False
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._drag_start = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._drag_start = None
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_start and (event.position().toPoint() - self._drag_start).manhattanLength() > 10:
            self._drag_start = None
            self.drag_started.emit()
        super().mouseMoveEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        pad = 4
        label_h = 12
        cw, ch = w - 2 * pad, h - 2 * pad - label_h

        # Background
        if self._hover:
            p.fillRect(0, 0, w, h, QColor(65, 65, 65))
        else:
            p.fillRect(0, 0, w, h, QColor(48, 48, 48))

        # Border
        p.setPen(QPen(QColor(80, 80, 80), 1))
        p.drawRoundedRect(1, 1, w - 2, h - 2, 3, 3)

        # Curve
        samples = self.preset.sample(40)
        pen_color = QColor(220, 180, 50) if self._hover else QColor(200, 160, 40)
        p.setPen(QPen(pen_color, 1.5))

        cx, cy = pad, pad
        path = QPainterPath()
        for i, (sx, sy) in enumerate(samples):
            px = cx + sx * cw
            py = cy + ch - sy * ch
            if i == 0:
                path.moveTo(px, py)
            else:
                path.lineTo(px, py)
        p.drawPath(path)

        # Label
        p.setPen(QColor(140, 140, 140))
        font = p.font()
        font.setPixelSize(9)
        p.setFont(font)
        label_rect = self.rect().adjusted(pad, h - label_h, -pad, 0)
        elided = p.fontMetrics().elidedText(self.preset.name, Qt.ElideRight, label_rect.width())
        p.drawText(label_rect, Qt.AlignCenter, elided)

        p.end()


class PresetGridPanel(QWidget):
    """Grid of CurveThumbnails with configurable layout.
    Defaults to 2 columns for narrow vertical window, scrollable."""

    preset_clicked = Signal(int)
    preset_drag_to_editor = Signal(int)

    def __init__(self, library: PresetLibrary, parent=None):
        super().__init__(parent)
        self.library = library
        self._cols = 3
        self._thumbnails = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(2)

        # Top bar
        top_bar = QHBoxLayout()
        top_bar.setSpacing(2)
        top_bar.addWidget(QLabel("Grid:"))
        self._grid_combo = QComboBox()
        self._grid_combo.addItems(["2 col", "3 col", "1 col"])
        self._grid_combo.setCurrentIndex(1)
        self._grid_combo.currentIndexChanged.connect(self._on_grid_changed)
        self._grid_combo.setFixedWidth(60)
        top_bar.addWidget(self._grid_combo)
        top_bar.addStretch()

        self._edit_btn = QPushButton("Edit")
        self._edit_btn.setCheckable(True)
        self._edit_btn.setFixedWidth(40)
        self._edit_btn.toggled.connect(self._on_edit_toggled)
        top_bar.addWidget(self._edit_btn)

        layout.addLayout(top_bar)

        # Scrollable grid
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setFrameShape(QScrollArea.NoFrame)

        self._grid_widget = QWidget()
        self._grid_layout = QGridLayout(self._grid_widget)
        self._grid_layout.setSpacing(3)
        self._grid_layout.setContentsMargins(0, 0, 0, 0)

        self._scroll.setWidget(self._grid_widget)
        layout.addWidget(self._scroll, 1)

        self._edit_mode = False
        self._populate()

    def _on_grid_changed(self, idx):
        configs = [2, 3, 1]
        self._cols = configs[idx]
        self._populate()

    def _on_edit_toggled(self, checked):
        self._edit_mode = checked
        self._edit_btn.setText("Done" if checked else "Edit")

    def refresh(self):
        self._populate()

    def _populate(self):
        for thumb in self._thumbnails:
            thumb.setParent(None)
            thumb.deleteLater()
        self._thumbnails.clear()

        for i, preset in enumerate(self.library):
            thumb = CurveThumbnail(preset)
            thumb.clicked.connect(lambda idx=i: self._on_thumb_click(idx))
            thumb.drag_started.connect(lambda idx=i: self.preset_drag_to_editor.emit(idx))
            thumb.setContextMenuPolicy(Qt.CustomContextMenu)
            thumb.customContextMenuRequested.connect(lambda pos, idx=i: self._context_menu(idx, pos))
            self._thumbnails.append(thumb)
            row = i // self._cols
            col = i % self._cols
            self._grid_layout.addWidget(thumb, row, col)

    def _on_thumb_click(self, index: int):
        if self._edit_mode:
            old_name = self.library[index].name
            new_name, ok = QInputDialog.getText(
                self, "Rename preset", "Name:", text=old_name
            )
            if ok and new_name:
                self.library.rename(index, new_name)
                self._thumbnails[index].set_preset(self.library[index])
        else:
            self.preset_clicked.emit(index)

    def _context_menu(self, index: int, pos):
        menu = QMenu(self)
        act_rename = menu.addAction("Rename")
        act_delete = menu.addAction("Delete")
        action = menu.exec(self._thumbnails[index].mapToGlobal(pos))
        if action == act_rename:
            old_name = self.library[index].name
            new_name, ok = QInputDialog.getText(
                self, "Rename preset", "Name:", text=old_name
            )
            if ok and new_name:
                self.library.rename(index, new_name)
                self.refresh()
        elif action == act_delete:
            self.library.remove(index)
            self.refresh()
