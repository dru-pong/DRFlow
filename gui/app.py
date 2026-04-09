"""
CurveFlow — gui/app.py
Main application window with three view modes.
On macOS, the window is hosted inside a native NSPanel
so it can float over full-screen apps like DaVinci Resolve.
"""

import sys
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QSplitter, QToolBar, QStatusBar, QLabel, QMessageBox,
)
from PySide6.QtCore import Qt, QTimer, QSize
from PySide6.QtGui import QAction, QActionGroup, QIcon

from core.resolve_bridge import ResolveBridge
from core.preset_library import PresetLibrary
from core.curve import CurvePreset

from gui.preset_grid import PresetGridPanel
from gui.curve_editor import CurveEditorPanel


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("CurveFlow")
        self.setMinimumSize(220, 280)
        self.resize(300, 400)
        self.setMaximumWidth(400)

        # Core state
        self.bridge = ResolveBridge()
        self.library = PresetLibrary()
        self._editor_preset = CurvePreset("Custom", 0.25, 0.0, 0.75, 1.0)

        # Panels
        self.grid_panel = PresetGridPanel(self.library)
        self.editor_panel = CurveEditorPanel(self._editor_preset)

        # Connections
        self.grid_panel.preset_clicked.connect(self._on_preset_clicked)
        self.grid_panel.preset_drag_to_editor.connect(self._on_drag_to_editor)
        self.editor_panel.apply_requested.connect(self._on_editor_apply)
        self.editor_panel.save_to_library.connect(self._on_save_to_library)

        # Splitter for tandem view (vertical stack)
        self.splitter = QSplitter(Qt.Vertical)
        self.splitter.addWidget(self.editor_panel)
        self.splitter.addWidget(self.grid_panel)
        self.splitter.setStretchFactor(0, 2)
        self.splitter.setStretchFactor(1, 3)

        self.setCentralWidget(self.splitter)

        # Toolbar
        self._build_toolbar()

        # Status bar with timer
        self.status = QStatusBar()
        self.setStatusBar(self.status)
        self._status_label = QLabel("Not connected")
        self._timer_label = QLabel("")
        self.status.addWidget(self._status_label, 1)
        self.status.addPermanentWidget(self._timer_label)

        # Timer for reselect countdown
        self._countdown_timer = QTimer()
        self._countdown_timer.setInterval(200)
        self._countdown_timer.timeout.connect(self._update_timer)

        # Native panel ref (set by launch() on macOS)
        self._native_panel = None

        # On non-macOS or if native panel fails, use Qt's on-top hint
        if sys.platform != "darwin":
            self.setWindowFlag(Qt.WindowStaysOnTopHint, True)

        # Connect to Resolve
        self._try_connect()

        # Start in editor view
        self._set_view("editor")

    # ── Toolbar ──────────────────────────────────────────────

    def _build_toolbar(self):
        tb = QToolBar("Views")
        tb.setMovable(False)
        tb.setIconSize(QSize(16, 16))
        self.addToolBar(tb)

        view_group = QActionGroup(self)
        view_group.setExclusive(True)

        self._act_tandem = QAction("Both", self)
        self._act_tandem.setCheckable(True)
        self._act_tandem.triggered.connect(lambda: self._set_view("tandem"))
        view_group.addAction(self._act_tandem)

        self._act_library = QAction("Lib", self)
        self._act_library.setCheckable(True)
        self._act_library.triggered.connect(lambda: self._set_view("library"))
        view_group.addAction(self._act_library)

        self._act_editor = QAction("Edit", self)
        self._act_editor.setCheckable(True)
        self._act_editor.setChecked(True)
        self._act_editor.triggered.connect(lambda: self._set_view("editor"))
        view_group.addAction(self._act_editor)

        tb.addActions(view_group.actions())
        tb.addSeparator()

        self._act_ontop = QAction("Pin", self)
        self._act_ontop.setCheckable(True)
        self._act_ontop.setChecked(True)
        self._act_ontop.setToolTip("Keep window on top")
        self._act_ontop.triggered.connect(self._toggle_on_top)
        tb.addAction(self._act_ontop)

        tb.addSeparator()

        self._act_mode = QAction("▶", self)
        self._act_mode.setCheckable(True)
        self._act_mode.setChecked(True)
        self._act_mode.setToolTip("Playhead mode (only pair at playhead)\nClick to toggle All mode")
        self._act_mode.triggered.connect(self._toggle_apply_mode)
        tb.addAction(self._act_mode)

        tb.addSeparator()

        act_reconnect = QAction("Re", self)
        act_reconnect.setToolTip("Reconnect to Resolve")
        act_reconnect.triggered.connect(self._try_connect)
        tb.addAction(act_reconnect)

    def _set_view(self, mode: str):
        if mode == "tandem":
            self.editor_panel.show()
            self.grid_panel.show()
            self._resize_panel(300, 620)
        elif mode == "library":
            self.editor_panel.hide()
            self.grid_panel.show()
            self._resize_panel(300, 400)
        elif mode == "editor":
            self.editor_panel.show()
            self.grid_panel.hide()
            self._resize_panel(300, 400)

    def _resize_panel(self, w, h):
        """Resize the native panel (or Qt window) smoothly."""
        if self._native_panel and self._native_panel._panel:
            try:
                from Foundation import NSSize
                panel = self._native_panel._panel
                frame = panel.frame()
                # Keep top-right corner fixed: adjust origin.y
                old_h = frame.size.height
                frame.origin.y += old_h - h
                frame.size.width = w
                frame.size.height = h
                panel.setFrame_display_animate_(frame, True, True)
            except Exception:
                self.resize(w, h)
        else:
            self.resize(w, h)

    def _toggle_on_top(self, checked: bool):
        if self._native_panel:
            # Native panel is always on top; toggling hides/shows
            if checked:
                self._native_panel.show()
            else:
                # Lower the panel level instead of hiding
                try:
                    from AppKit import NSNormalWindowLevel, NSFloatingWindowLevel
                    panel = self._native_panel._panel
                    if panel:
                        panel.setLevel_(
                            NSFloatingWindowLevel if checked else NSNormalWindowLevel
                        )
                except Exception:
                    pass
        else:
            self.setWindowFlag(Qt.WindowStaysOnTopHint, checked)
            self.show()

    def _toggle_apply_mode(self, checked: bool):
        """Toggle between playhead mode and all-pairs mode."""
        if checked:
            self.bridge.apply_mode = "playhead"
            self._act_mode.setText("▶")
            self._act_mode.setToolTip("Playhead mode (only pair at playhead)\nClick to toggle All mode")
            self._status_label.setText("Mode: playhead")
        else:
            self.bridge.apply_mode = "all"
            self._act_mode.setText("∞")
            self._act_mode.setToolTip("All mode (every keyframe pair)\nClick to toggle Playhead mode")
            self._status_label.setText("Mode: all pairs")

    # ── Resolve connection ───────────────────────────────────

    def _try_connect(self):
        if self.bridge.connect():
            self._status_label.setText("Connected")
        else:
            self._status_label.setText("Not connected")

    # ── Preset grid interactions ─────────────────────────────

    def _on_preset_clicked(self, index: int):
        preset = self.library.get(index)
        if preset is None:
            return

        if not self.bridge.is_connected:
            self._status_label.setText("Not connected")
            return

        if not self.bridge.can_apply_without_reselect:
            try:
                splines = self.bridge.get_selected_splines()
                if not splines:
                    self._status_label.setText("No splines found")
                    return
                self._status_label.setText(
                    f"{len(splines)} spline(s) — '{preset.name}'"
                )
            except RuntimeError as e:
                self._status_label.setText(str(e))
                return
        else:
            self._status_label.setText(f"→ '{preset.name}'")

        ok = self.bridge.apply_preset(preset)
        if ok:
            self._status_label.setText(f"Applied '{preset.name}'")
            self._countdown_timer.start()
        else:
            self._status_label.setText("Failed to apply")

    def _on_drag_to_editor(self, index: int):
        preset = self.library.get(index)
        if preset:
            self._editor_preset = CurvePreset(
                preset.name, preset.hx1, preset.hy1, preset.hx2, preset.hy2
            )
            self.editor_panel.set_preset(self._editor_preset)

    # ── Editor interactions ──────────────────────────────────

    def _on_editor_apply(self, preset: CurvePreset):
        if not self.bridge.is_connected:
            self._status_label.setText("Not connected")
            return

        if not self.bridge.can_apply_without_reselect:
            try:
                splines = self.bridge.get_selected_splines()
                if not splines:
                    self._status_label.setText("No splines found")
                    return
            except RuntimeError as e:
                self._status_label.setText(str(e))
                return

        ok = self.bridge.apply_preset(preset)
        if ok:
            self._status_label.setText("Applied editor curve")
            self._countdown_timer.start()
        else:
            self._status_label.setText("Failed to apply")

    def _on_save_to_library(self, preset: CurvePreset):
        self.library.add(preset)
        self.grid_panel.refresh()
        self._status_label.setText(f"Saved '{preset.name}'")

    # ── Timer ────────────────────────────────────────────────

    def _update_timer(self):
        remaining = self.bridge.reselect_time_remaining
        if remaining > 0:
            self._timer_label.setText(f"{remaining:.0f}s")
        else:
            self._timer_label.setText("")
            self._countdown_timer.stop()


def launch():
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")

    # Dark palette to match Resolve's look
    from PySide6.QtGui import QPalette, QColor
    palette = QPalette()
    palette.setColor(QPalette.Window, QColor(42, 42, 42))
    palette.setColor(QPalette.WindowText, QColor(208, 208, 208))
    palette.setColor(QPalette.Base, QColor(32, 32, 32))
    palette.setColor(QPalette.AlternateBase, QColor(48, 48, 48))
    palette.setColor(QPalette.ToolTipBase, QColor(60, 60, 60))
    palette.setColor(QPalette.ToolTipText, QColor(208, 208, 208))
    palette.setColor(QPalette.Text, QColor(208, 208, 208))
    palette.setColor(QPalette.Button, QColor(52, 52, 52))
    palette.setColor(QPalette.ButtonText, QColor(208, 208, 208))
    palette.setColor(QPalette.BrightText, QColor(255, 255, 255))
    palette.setColor(QPalette.Highlight, QColor(200, 160, 40))
    palette.setColor(QPalette.HighlightedText, QColor(0, 0, 0))
    app.setPalette(palette)

    win = MainWindow()

    # On macOS, set accessory mode and host inside a native NSPanel
    native_panel = None
    if sys.platform == "darwin":
        try:
            from gui.native_panel import NativePanel, is_supported, set_accessory_app
            if is_supported():
                # Set accessory activation policy — removes Dock icon
                # but allows the window to join full-screen spaces
                set_accessory_app()

                # Position Qt window where the NSPanel will appear
                # so if there's any flash, it's in the right spot
                from PySide6.QtGui import QScreen
                screen = QApplication.primaryScreen()
                geo = screen.availableGeometry()
                win.move(geo.right() - 310, geo.center().y() - 200)
                win.show()
                app.processEvents()

                native_panel = NativePanel(win, width=300, height=400)
                native_panel.setup()
                win._native_panel = native_panel
                print("[CurveFlow] Native NSPanel active — will float over full-screen apps")
        except Exception as e:
            print(f"[CurveFlow] NSPanel setup failed, using Qt window: {e}")
            native_panel = None

    # If native panel didn't work, show Qt window normally
    if native_panel is None:
        win.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        win.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    launch()
