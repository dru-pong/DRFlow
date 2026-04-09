# CurveFlow

Preset bezier curve easing for DaVinci Resolve Fusion — apply smooth animation curves with one click.

## Install

1. Download the latest release for your platform (`.zip`)
2. Unzip it
3. **Mac**: Move `CurveFlow.app` to your Applications folder. Double-click to run.
4. **Windows**: Run `CurveFlow.exe` from the unzipped folder.

## Setup

CurveFlow connects to DaVinci Resolve over its scripting API. You need to enable this once:

1. Open DaVinci Resolve
2. Go to **Preferences → System → General**
3. Set **External scripting using** to **Local**
4. Restart Resolve

## How to use

1. Open Resolve and go to the **Fusion** page
2. Launch **CurveFlow** — it floats on top of Resolve
3. Select a tool with animated parameters (e.g. a Transform with keyframed Size)
4. Click any preset curve in the grid — done!

### Views

- **Tandem** — Editor + Library side by side (default)
- **Library** — Just the preset grid
- **Editor** — Just the curve editor canvas

### Editor

- Drag the blue (P1) and orange (P2) handles to shape a curve
- Type exact values in the number fields (supports negatives for overshoot)
- **Apply (Ctrl+B)** pushes the editor curve to Fusion
- **Flip** reverses the curve direction
- **Mirror V / Mirror H** mirrors vertically or horizontally
- **+ Library** saves your custom curve as a preset

### Library

- Click a preset to apply it instantly
- Switch presets within 15 seconds without reselecting keyframes
- Right-click a preset to rename or delete it
- Use the grid dropdown to change layout (2×5, 3×4, etc.)
- Click **Edit** to enter edit mode for renaming

### Keyboard shortcuts

| Shortcut | Action |
|----------|--------|
| Ctrl+B | Apply editor curve to selected keyframes |

## Supported parameter types

| Type | Status |
|------|--------|
| BezierSpline (Size, Blend, Angle, etc.) | ✅ Fully working |
| PolyPath displacement (Center, Pivot) | ⚠️ Read-only (Fusion API limitation) |

## Building from source

```bash
# Clone and set up
git clone https://github.com/yourname/curveflow.git
cd curveflow
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Run directly
python main.py

# Build standalone app
pip install pyinstaller
python build.py
```

## License

MIT
