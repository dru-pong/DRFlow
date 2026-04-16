"""
CurveFlow — gui/spline_selector.py
Compact checklist showing animated parameters found on the selected tool.
Users check/uncheck which parameters a preset should be applied to.
"""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QCheckBox,
    QPushButton, QScrollArea, QSizePolicy, QFrame,
)
from PySide6.QtCore import Qt, Signal

from core.resolve_bridge import SplineInfo
from typing import List


class SplineRow(QFrame):
    """A single row: checkbox + parameter name + keyframe count."""

    toggled = Signal(int, bool)  # (index, checked)

    def __init__(self, index: int, spline: SplineInfo, parent=None):
        super().__init__(parent)
        self.index = index
        self.setFrameShape(QFrame.NoFrame)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 2, 4, 2)
        layout.setSpacing(4)

        self.checkbox = QCheckBox()
        self.checkbox.setChecked(True)
        self.checkbox.setFocusPolicy(Qt.NoFocus)
        self.checkbox.toggled.connect(lambda checked: self.toggled.emit(self.index, checked))
        layout.addWidget(self.checkbox)

        # Parameter name — truncate tool name, show input name prominently
        short_tool = spline.tool_name
        if len(short_tool) > 12:
            short_tool = short_tool[:11] + "…"
        label_text = f"{spline.input_name}"
        self.name_label = QLabel(label_text)
        self.name_label.setToolTip(f"{spline.tool_name}.{spline.input_name} ({spline.spline_type})")
        self.name_label.setStyleSheet("color: #d0d0d0; font-size: 11px;")
        layout.addWidget(self.name_label, 1)

        # Keyframe count badge
        n_kf = len(spline.keyframes)
        self.kf_label = QLabel(f"{n_kf}kf")
        self.kf_label.setStyleSheet("color: #888888; font-size: 10px;")
        self.kf_label.setFixedWidth(28)
        layout.addWidget(self.kf_label)

        # Type indicator
        type_short = "1D" if spline.spline_type == "BezierSpline" else "2D"
        type_color = "#6494ed" if type_short == "1D" else "#ed9a64"
        self.type_label = QLabel(type_short)
        self.type_label.setStyleSheet(f"color: {type_color}; font-size: 10px; font-weight: bold;")
        self.type_label.setFixedWidth(20)
        layout.addWidget(self.type_label)

    def set_checked(self, checked: bool):
        self.checkbox.blockSignals(True)
        self.checkbox.setChecked(checked)
        self.checkbox.blockSignals(False)


class SplineSelectorPanel(QWidget):
    """Panel showing a checklist of animated parameters.
    Sits above the editor/library in the layout."""

    selection_changed = Signal()  # emitted when user toggles any checkbox

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rows: List[SplineRow] = []
        self._splines: List[SplineInfo] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(2)

        # Header with All/None buttons
        header = QHBoxLayout()
        header.setSpacing(3)

        title = QLabel("Parameters")
        title.setStyleSheet("color: #aaaaaa; font-size: 10px; font-weight: bold; text-transform: uppercase;")
        header.addWidget(title)
        header.addStretch()

        self._btn_all = QPushButton("All")
        self._btn_all.setFixedSize(32, 18)
        self._btn_all.setFocusPolicy(Qt.NoFocus)
        self._btn_all.setStyleSheet("font-size: 10px; padding: 0px;")
        self._btn_all.clicked.connect(self._check_all)
        header.addWidget(self._btn_all)

        self._btn_none = QPushButton("None")
        self._btn_none.setFixedSize(36, 18)
        self._btn_none.setFocusPolicy(Qt.NoFocus)
        self._btn_none.setStyleSheet("font-size: 10px; padding: 0px;")
        self._btn_none.clicked.connect(self._check_none)
        header.addWidget(self._btn_none)

        self._btn_refresh = QPushButton("⟳")
        self._btn_refresh.setFixedSize(22, 18)
        self._btn_refresh.setFocusPolicy(Qt.NoFocus)
        self._btn_refresh.setToolTip("Re-scan selected tool")
        self._btn_refresh.setStyleSheet("font-size: 12px; padding: 0px;")
        header.addWidget(self._btn_refresh)

        layout.addLayout(header)

        # Scrollable list of spline rows
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setFrameShape(QScrollArea.NoFrame)
        # Starts collapsed, grows to fit content, scrolls past 5 rows
        self._row_height = 28
        self._max_visible_rows = 5
        self._scroll.setMaximumHeight(0)

        self._list_widget = QWidget()
        self._list_layout = QVBoxLayout(self._list_widget)
        self._list_layout.setContentsMargins(0, 0, 0, 0)
        self._list_layout.setSpacing(1)
        self._list_layout.addStretch()

        self._scroll.setWidget(self._list_widget)
        layout.addWidget(self._scroll)

        # Empty state label
        self._empty_label = QLabel("No parameters found")
        self._empty_label.setStyleSheet("color: #666666; font-size: 10px;")
        self._empty_label.setAlignment(Qt.AlignCenter)
        self._list_layout.insertWidget(0, self._empty_label)

    @property
    def refresh_button(self):
        """Expose refresh button so MainWindow can connect it."""
        return self._btn_refresh

    def set_splines(self, splines: List[SplineInfo]):
        """Update the list with newly discovered splines."""
        # Clear old rows
        for row in self._rows:
            row.setParent(None)
            row.deleteLater()
        self._rows.clear()
        self._splines = splines

        if not splines:
            self._empty_label.show()
            self._scroll.setMaximumHeight(0)
            return

        self._empty_label.hide()

        for i, sp in enumerate(splines):
            row = SplineRow(i, sp)
            row.toggled.connect(self._on_row_toggled)
            self._rows.append(row)
            # Insert before the stretch
            self._list_layout.insertWidget(self._list_layout.count() - 1, row)

        # Size to fit content, cap at max visible rows
        visible = min(len(splines), self._max_visible_rows)
        self._scroll.setMaximumHeight(visible * self._row_height)

    def _on_row_toggled(self, index: int, checked: bool):
        self.selection_changed.emit()

    def get_selected_indices(self) -> List[int]:
        """Return indices of checked splines."""
        return [row.index for row in self._rows if row.checkbox.isChecked()]

    def get_selected_splines(self) -> List[SplineInfo]:
        """Return the SplineInfo objects that are checked."""
        indices = self.get_selected_indices()
        return [self._splines[i] for i in indices if i < len(self._splines)]

    def _check_all(self):
        for row in self._rows:
            row.set_checked(True)
        self.selection_changed.emit()

    def _check_none(self):
        for row in self._rows:
            row.set_checked(False)
        self.selection_changed.emit()
