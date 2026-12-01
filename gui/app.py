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
from PySide6.QtCore import Qt, QSize, QTimer
from PySide6.QtGui import QAction, QActionGroup, QIcon

from core.resolve_bridge import ResolveBridge
from core.preset_library import PresetLibrary
from core.curve import CurvePreset

from gui.preset_grid import PresetGridPanel
from gui.curve_editor import CurveEditorPanel
from gui.spline_selector import SplineSelectorPanel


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
        self.spline_selector = SplineSelectorPanel()

        # Connections
        self.grid_panel.preset_clicked.connect(self._on_preset_clicked)
        self.grid_panel.preset_drag_to_editor.connect(self._on_drag_to_editor)
        self.editor_panel.apply_requested.connect(self._on_editor_apply)
        self.editor_panel.save_to_library.connect(self._on_save_to_library)
        self.spline_selector.refresh_button.clicked.connect(self._on_scan_splines)

        # Main content: spline selector on top, then splitter with editor/library
        central = QWidget()
        central_layout = QVBoxLayout(central)
        central_layout.setContentsMargins(0, 0, 0, 0)
        central_layout.setSpacing(0)

        central_layout.addWidget(self.spline_selector)

        # Splitter for tandem view (vertical stack)
        self.splitter = QSplitter(Qt.Vertical)
        self.splitter.addWidget(self.editor_panel)
        self.splitter.addWidget(self.grid_panel)
        self.splitter.setStretchFactor(0, 2)
        self.splitter.setStretchFactor(1, 3)

        central_layout.addWidget(self.splitter, 1)

        self.setCentralWidget(central)

        # Toolbar
        self._build_toolbar()

        # Status bar
        self.status = QStatusBar()
        self.setStatusBar(self.status)
        self._status_label = QLabel("Not connected")
        self.status.addWidget(self._status_label, 1)

        # Native panel ref (set by launch() on macOS)
        self._native_panel = None
        self._ready = False  # suppress animated resizes until launch is complete

        # On non-macOS or if native panel fails, use Qt's on-top hint
        if sys.platform != "darwin":
            self.setWindowFlag(Qt.WindowStaysOnTopHint, True)

        # Connect to Resolve
        self._try_connect()

        # Poll for tool selection changes
        self._last_tool_names: list = []
        self._poll_timer = QTimer()
        self._poll_timer.setInterval(800)
        self._poll_timer.timeout.connect(self._poll_selection)
        self._poll_timer.start()

        # Prevent all widgets from stealing keyboard focus from Resolve.
        # This ensures spacebar/shortcuts still go to Resolve after clicking
        # in CurveFlow. Spinboxes get ClickFocus so they can be edited when
        # explicitly clicked, but release focus on Enter/Return.
        self._set_no_focus_policy()

        # Start in editor view
        self._set_view("editor")

    def _set_no_focus_policy(self):
        """Set NoFocus on all widgets so keyboard input goes to Resolve.
        Spinboxes get ClickFocus so users can still type values, but they
        clear focus on Enter/Return so control returns to Resolve."""
        from PySide6.QtWidgets import QAbstractButton, QComboBox, QAbstractSpinBox
        for w in self.findChildren(QWidget):
            if isinstance(w, QAbstractSpinBox):
                w.setFocusPolicy(Qt.ClickFocus)
            elif isinstance(w, (QAbstractButton, QComboBox)):
                w.setFocusPolicy(Qt.NoFocus)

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

        act_copy = QAction("Copy", self)
        act_copy.setToolTip("Copy easing under playhead from Resolve into editor")
        act_copy.triggered.connect(self._on_copy_from_resolve)
        tb.addAction(act_copy)

        act_reconnect = QAction("Re", self)
        act_reconnect.setToolTip("Reconnect to Resolve")
        act_reconnect.triggered.connect(self._try_connect)
        tb.addAction(act_reconnect)

    def _set_view(self, mode: str):
        self._current_view = mode
        if mode == "tandem":
            self.editor_panel.show()
            self.grid_panel.show()
        elif mode == "library":
            self.editor_panel.hide()
            self.grid_panel.show()
        elif mode == "editor":
            self.editor_panel.show()
            self.grid_panel.hide()
        self._refresh_size()

    def _refresh_size(self):
        """Recalculate window height based on current view + selector content."""
        mode = getattr(self, '_current_view', 'editor')
        selector_h = self.spline_selector.sizeHint().height()
        if mode == "tandem":
            base = 640
        else:
            base = 420
        self._resize_panel(300, base + selector_h)

    def _resize_panel(self, w, h):
        """Resize the native panel (or Qt window).
        Animates only after launch is complete (_ready flag)."""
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
                panel.setFrame_display_animate_(frame, True, self._ready)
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
            self._on_scan_splines()
        else:
            self._status_label.setText("Not connected")

    def _on_scan_splines(self):
        """Scan the selected tool for animated parameters and update the selector."""
        if not self.bridge.is_connected:
            self._status_label.setText("Not connected")
            return
        try:
            self._last_tool_names = self.bridge.get_selected_tool_names()
            splines = self.bridge.scan_splines()
            self.spline_selector.set_splines(splines)
            self._refresh_size()
            if splines:
                self._status_label.setText(f"Found {len(splines)} parameter(s)")
            else:
                self._status_label.setText("No animated parameters found")
        except Exception as e:
            self._status_label.setText(str(e))
            self.spline_selector.set_splines([])
            self._refresh_size()

    def _poll_selection(self):
        """Check if the selected tool changed and auto-refresh if so."""
        if not self.bridge.is_connected:
            return
        try:
            current = self.bridge.get_selected_tool_names()
            if current != self._last_tool_names:
                self._on_scan_splines()
        except Exception:
            pass

    # ── Preset grid interactions ─────────────────────────────

    def _on_preset_clicked(self, index: int):
        preset = self.library.get(index)
        if preset is None:
            return

        if not self.bridge.is_connected:
            self._status_label.setText("Not connected")
            return

        selected = self.spline_selector.get_selected_splines()
        if not selected:
            self._status_label.setText("No parameters selected")
            return

        self._status_label.setText(f"→ '{preset.name}'")
        ok = self.bridge.apply_preset(preset, splines=selected)
        if ok:
            self._status_label.setText(f"Applied '{preset.name}' to {len(selected)} param(s)")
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

        selected = self.spline_selector.get_selected_splines()
        if not selected:
            self._status_label.setText("No parameters selected")
            return

        ok = self.bridge.apply_preset(preset, splines=selected)
        if ok:
            self._status_label.setText(f"Applied editor curve to {len(selected)} param(s)")
        else:
            self._status_label.setText("Failed to apply")

    def _on_save_to_library(self, preset: CurvePreset):
        self.library.add(preset)
        self.grid_panel.refresh()
        self._status_label.setText(f"Saved '{preset.name}'")

    def _on_copy_from_resolve(self):
        """Read the easing under the playhead from Resolve and load it
        into the editor canvas. If the user has specific parameters
        checked in the spline selector, prefer those; otherwise read
        from any animated parameter on the selected tool."""
        if not self.bridge.is_connected:
            self._status_label.setText("Not connected")
            return

        # Match the same source as the apply direction: checked params first
        selected = self.spline_selector.get_selected_splines()
        splines = selected if selected else None

        preset = self.bridge.extract_preset_at_playhead(
            splines=splines, name="Copied"
        )

        if preset is None:
            if not selected and not self.bridge._cached_splines:
                self._status_label.setText("No animated parameters found")
            else:
                self._status_label.setText("Playhead not between two keyframes")
            return

        # Replace the editor's preset and refresh the canvas
        self._editor_preset = preset
        self.editor_panel.set_preset(preset)

        # If we're in Lib-only view, switch to editor so the user can see it
        if getattr(self, "_current_view", "editor") == "library":
            self._act_editor.setChecked(True)
            self._set_view("editor")

        self._status_label.setText(
            f"Copied  P1=({preset.hx1:.2f},{preset.hy1:.2f}) "
            f"P2=({preset.hx2:.2f},{preset.hy2:.2f})"
        )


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
                set_accessory_app()

                from PySide6.QtGui import QScreen
                screen = QApplication.primaryScreen()
                geo = screen.availableGeometry()

                # Calculate the correct size before showing anything
                # by doing a layout pass on the hidden window
                win.resize(300, 420)
                app.processEvents()
                win._refresh_size()
                app.processEvents()
                target_w = win.width()
                target_h = win.height()

                # Position Qt window exactly where the panel will be
                win.move(geo.right() - target_w - 10, geo.center().y() - target_h // 2)
                win.show()
                app.processEvents()

                # Create NSPanel at the already-correct size — no resize needed
                native_panel = NativePanel(win, width=target_w, height=target_h)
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

    # All setup done — enable animated resizes from now on
    win._ready = True

    sys.exit(app.exec())


if __name__ == "__main__":
    launch()
