# DRflow

Bezier easing curves for DaVinci Resolve Fusion on macOS.

Apply smooth, professional easing curves to your Fusion keyframes in one click. Stop dragging spline handles — pick a preset, click, done.

DRflow is a lightweight companion app that floats over DaVinci Resolve (even in full-screen mode) and applies preset bezier curves to any animated parameter on the Fusion page.

<!-- Add screenshots here -->
<!-- ![DRflow editor](screenshots/drflow-editor.png) -->
<!-- ![DRflow over Resolve](screenshots/drflow-resolve.png) -->

---

## Features

- **Instant apply** — Click a preset and your spline handles update immediately in Fusion
- **12 built-in presets** — Ease In, Ease Out, Ease In Out, Cubic variants, Back (overshoot), Snap, Anticipate, Linear
- **Curve editor** — Design custom bezier curves with draggable handles, numeric inputs, Flip, Mirror V, Mirror H
- **Save to library** — Save custom curves to your preset library, persists across sessions
- **Parameter selector** — Auto-detects animated parameters on the selected node with checkboxes to pick which ones get the curve
- **Auto-detect selection** — Refreshes automatically when you select a different node in Fusion
- **Playhead / All modes** — Apply to just the keyframe pair at the playhead, or every pair on the spline
- **Floats over full-screen Resolve** — Native macOS NSPanel stays on top without stealing keyboard focus
- **Dark theme** — Matches Resolve's UI
- **BezierSpline + PolyPath support** — Works with 1D parameters (Size, Blend, Angle, Distortion, etc.) and 2D displacement splines (Center, Pivot)

---

## Requirements

- **macOS** (Apple Silicon or Intel)
- **DaVinci Resolve Studio 18+** — external scripting API required (not available in the free version)
- **Python 3.12**

---

## Installation

```bash
git clone https://github.com/dru-pong/drflow.git
cd drflow

python3.12 -m venv .venv
source .venv/bin/activate

pip install PySide6 pyobjc-framework-Cocoa
```

### Resolve Setup

1. Open DaVinci Resolve → **Preferences**
2. Go to **System → General**
3. Set **External scripting using** to **Local**
4. On the Fusion page, go to **Fusion → Fusion Settings → Script**
5. Make sure **Python 3** is selected and no login is required
6. **Important:** If you've previously set `RESOLVE_SCRIPT_API`, `RESOLVE_SCRIPT_LIB`, or `RESOLVE_PYTHON3_HOME` via `launchctl`, clear them — stale values silently break the scripting connection

### Verify Connection

```bash
# Check that Fusion's scripting service is visible
dns-sd -B _fusion._tcp local.
```

---

## Usage

```bash
# Launch the GUI
source .venv/bin/activate
python main.py
```

### Quick Start

1. Open the **Fusion page** in DaVinci Resolve
2. Select a node with keyframed parameters (e.g. a Transform with animated Size)
3. DRflow auto-detects the animated parameters
4. Check/uncheck which parameters you want to affect
5. Click a preset in the grid or use the curve editor → **Apply**
6. Your spline handles update instantly in Fusion's spline editor

### Modes

- **▶ Playhead mode** (default) — applies the curve only to the keyframe pair surrounding the playhead
- **∞ All mode** — applies the curve to every consecutive keyframe pair on the spline

Toggle with the ▶ button in the toolbar.

### Views

- **Edit** — curve editor with graph, spinboxes, and action buttons
- **Lib** — scrollable grid of preset thumbnails (click to apply)
- **Both** — editor + library stacked vertically

### CLI Tools

```bash
python main.py --test     # Connect, read splines, apply a test preset
python main.py --debug    # Same as --test but dumps raw Fusion data
python main.py --dump     # Dump all inputs on the selected tool
python main.py --math     # Offline curve math test (no Resolve needed)
```

---

## Project Structure

```
drflow/
├── main.py                    # Entry point (GUI, --test, --debug, --dump, --math)
├── requirements.txt
├── core/
│   ├── curve.py               # Bezier math, 12 built-in presets, handle mapping
│   ├── preset_library.py      # JSON CRUD, import/export, platform config paths
│   └── resolve_bridge.py      # Resolve/Fusion connection, keyframe read/write
├── gui/
│   ├── app.py                 # Main window, view modes, toolbar, NSPanel integration
│   ├── curve_editor.py        # Interactive bezier canvas with draggable handles
│   ├── preset_grid.py         # NxM thumbnail grid, scrollable, right-click menu
│   ├── spline_selector.py     # Parameter checklist with auto-detection
│   ├── native_panel.py        # macOS NSPanel wrapper for full-screen floating
│   └── settings_panel.py      # Reserved for future use
├── build.py                   # PyInstaller packaging
├── install.py                 # Copies launcher to Resolve Scripts folder
└── DRflow_Launch.py           # Launcher script for Resolve's Scripts menu
```

---

## How It Works

### Curve Math

Presets are defined as cubic bezier curves in normalized 0–1 space, the same format as CSS `cubic-bezier()`. When applied, the normalized control points are mapped to the actual time range and value range of the keyframe pair, producing Fusion-compatible handle offsets.

### Spline Types

- **BezierSpline** — standard 1D parameters. Handles are written via `SetKeyFrames()` in a single call.
- **PolyPath** — 2D point parameters (Center, Pivot). DRflow targets the child Displacement BezierSpline which controls timing along the motion path. Requires a two-pass write strategy due to a Fusion API quirk where the first keyframe's right handle is silently rejected in bulk writes.

### Full-Screen Floating (macOS)

DRflow uses a native `NSPanel` subclass (not `NSWindow`) with accessory activation policy to float over full-screen apps. The panel refuses key window status so keyboard shortcuts always go to Resolve. Window level 27, `canJoinAllSpaces`, and `fullScreenAuxiliary` flags make this work.

---

## Known Limitations

- **macOS only** — the NSPanel floating approach is macOS-specific. On Windows, `WindowStaysOnTopHint` works over full-screen apps natively (no special handling needed)
- **Resolve Studio required** — the external scripting API isn't available in the free version of DaVinci Resolve
- **No keyframe selection detection** — Fusion's API doesn't expose which keyframes are selected. DRflow uses the playhead position to determine which keyframe pair to target
- **No Dock icon** — required tradeoff for floating over full-screen apps (accessory activation policy)

---

## Contributing

Pull requests welcome. If you're on Windows and want to add Windows support, the main work is replacing `gui/native_panel.py` — everything else is cross-platform.

Areas that could use help:

- Windows support
- Settings panel (theme colors, layout options)
- Import/export preset UI
- PyInstaller packaging
- Keyboard shortcuts for preset application

---

## Credits

Inspired by [Flowy](https://paricovfx.gumroad.com/l/flowy) by Pico VFX (Windows-only).

---

## License

MIT
