"""
CurveFlow — gui/native_panel.py
Creates a native macOS NSPanel and reparents Qt's content view into it.
Sets the app to accessory activation policy so it can join full-screen spaces.

Key insights:
  - NSPanel with fullScreenAuxiliary CAN float over full-screen apps
  - But ONLY if the app uses accessory activation policy (no Dock icon)
  - This is how Grammarly, 1Password popups, etc. work on macOS
  - Window level 27 (above status bar level 25) matches Grammarly's level
"""

import sys
import ctypes
import ctypes.util


def is_supported():
    """Check if native panel is supported (macOS + pyobjc available)."""
    if sys.platform != "darwin":
        return False
    try:
        import AppKit
        import objc
        return True
    except ImportError:
        return False


def set_accessory_app():
    """Set the app to accessory activation policy.
    This removes the Dock icon and menu bar, which is required
    for windows to appear over full-screen apps.
    Call this BEFORE creating any windows."""
    try:
        from AppKit import NSApp, NSApplication
        # NSApplicationActivationPolicyAccessory = 1
        NSApp.setActivationPolicy_(1)
    except Exception as e:
        print(f"[CurveFlow] Failed to set accessory policy: {e}")


def _create_non_key_panel_class():
    """Create an NSPanel subclass that never becomes the key window.
    This ensures keyboard input (spacebar, shortcuts, etc.) always
    stays with DaVinci Resolve even after clicking inside CurveFlow."""
    import objc
    from AppKit import NSPanel

    class NonKeyPanel(NSPanel):
        def canBecomeKeyWindow(self):
            return False

    return NonKeyPanel


_NonKeyPanel = None


class NativePanel:
    """
    Wraps a QMainWindow's content inside a native macOS NSPanel.
    The NSPanel can float over full-screen apps when the app
    is running in accessory mode.
    """

    def __init__(self, qt_window, width=280, height=580):
        self.qt_window = qt_window
        self._width = width
        self._height = height
        self._panel = None
        self._qt_ns_view = None
        self._delegate = None

    def setup(self):
        """Create the NSPanel and move Qt's view into it.
        Call this AFTER qt_window.show() so the NSView exists."""
        global _NonKeyPanel
        if _NonKeyPanel is None:
            _NonKeyPanel = _create_non_key_panel_class()

        import objc
        from AppKit import (
            NSPanel, NSApp, NSScreen,
            NSWindowStyleMaskTitled,
            NSWindowStyleMaskClosable,
            NSWindowStyleMaskResizable,
            NSWindowStyleMaskUtilityWindow,
            NSWindowStyleMaskNonactivatingPanel,
            NSBackingStoreBuffered,
        )
        from Foundation import NSRect, NSPoint, NSSize

        # ── 1. Get Qt's NSView ──
        win_id = self.qt_window.winId()
        if not win_id:
            raise RuntimeError("Qt window has no winId")

        self._qt_ns_view = objc.objc_object(
            c_void_p=ctypes.c_void_p(int(win_id))
        )

        qt_ns_window = self._qt_ns_view.window()
        qt_content_view = qt_ns_window.contentView()

        # ── 2. Calculate position (right side of screen) ──
        screen = NSScreen.mainScreen()
        screen_frame = screen.visibleFrame()
        panel_x = screen_frame.origin.x + screen_frame.size.width - self._width - 10
        panel_y = screen_frame.origin.y + (screen_frame.size.height - self._height) / 2

        panel_rect = NSRect(
            NSPoint(panel_x, panel_y),
            NSSize(self._width, self._height)
        )

        # ── 3. Create the NSPanel ──
        # nonactivatingPanel: clicking the panel doesn't activate our app
        # (so Resolve stays the active app and keeps receiving shortcuts)
        style = (
            NSWindowStyleMaskTitled
            | NSWindowStyleMaskClosable
            | NSWindowStyleMaskResizable
            | NSWindowStyleMaskNonactivatingPanel
            | NSWindowStyleMaskUtilityWindow
        )

        self._panel = _NonKeyPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            panel_rect,
            style,
            NSBackingStoreBuffered,
            False,
        )

        self._panel.setTitle_("CurveFlow")

        # Panel-specific settings
        self._panel.setFloatingPanel_(True)
        self._panel.setHidesOnDeactivate_(False)
        self._panel.setWorksWhenModal_(True)

        # Window level 27 — matches Grammarly's observed level
        # This is above NSStatusWindowLevel (25) and NSMainMenuWindowLevel (24)
        self._panel.setLevel_(27)

        # Collection behavior — the critical flags:
        #   canJoinAllSpaces      (1 << 0) — appear on every Space
        #   fullScreenAuxiliary   (1 << 8) — can join full-screen spaces
        self._panel.setCollectionBehavior_((1 << 0) | (1 << 8))

        # Visual styling — match Resolve's dark look
        self._panel.setTitlebarAppearsTransparent_(True)
        self._panel.setTitleVisibility_(1)  # NSWindowTitleHidden
        self._panel.setMovableByWindowBackground_(True)

        # Dark appearance
        try:
            from AppKit import NSAppearance
            dark = NSAppearance.appearanceNamed_("NSAppearanceNameDarkAqua")
            if dark:
                self._panel.setAppearance_(dark)
        except Exception:
            pass

        # Min/max size
        self._panel.setMinSize_(NSSize(220, 280))
        self._panel.setMaxSize_(NSSize(400, 1200))

        # ── 4. Reparent Qt's content view into the NSPanel ──
        qt_content_view.retain()
        qt_ns_window.setContentView_(None)
        self._panel.setContentView_(qt_content_view)
        qt_content_view.release()

        # ── 5. Set up delegate to handle close/resize ──
        self._delegate = _PanelDelegate.alloc().initWithQtWindow_(self.qt_window)
        self._panel.setDelegate_(self._delegate)

        # ── 6. Hide Qt's original window and show the panel ──
        qt_ns_window.orderOut_(None)
        self._panel.makeKeyAndOrderFront_(None)

    def show(self):
        if self._panel:
            self._panel.makeKeyAndOrderFront_(None)

    def hide(self):
        if self._panel:
            self._panel.orderOut_(None)

    def close(self):
        if self._panel:
            self._panel.close()
            self._panel = None


def _create_delegate_class():
    """Create an ObjC delegate class for the NSPanel."""
    import objc
    from Foundation import NSObject

    class PanelDelegate(NSObject):
        _qt_window = None

        def initWithQtWindow_(self, qt_window):
            self = objc.super(PanelDelegate, self).init()
            if self:
                self._qt_window = qt_window
            return self

        def windowShouldClose_(self, sender):
            if self._qt_window:
                from PySide6.QtWidgets import QApplication
                app = QApplication.instance()
                if app:
                    app.quit()
            return True

        def windowDidResize_(self, notification):
            panel = notification.object()
            if panel and self._qt_window:
                frame = panel.contentView().frame()
                self._qt_window.resize(
                    int(frame.size.width),
                    int(frame.size.height)
                )

    return PanelDelegate


_PanelDelegate = _create_delegate_class()
