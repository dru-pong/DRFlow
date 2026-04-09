#!/usr/bin/env python3
"""
CurveFlow — Fusion Script Launcher

Place this file in your Fusion Scripts folder:
  Mac:     ~/Library/Application Support/Blackmagic Design/DaVinci Resolve/Fusion/Scripts/Comp/
  Windows: %APPDATA%\Blackmagic Design\DaVinci Resolve\Fusion\Scripts\Comp\
  Linux:   ~/.local/share/DaVinciResolve/Fusion/Scripts/Comp/

It will appear in Resolve under: Workspace > Scripts > CurveFlow_Launch

When run, it launches the CurveFlow GUI as a subprocess so it doesn't
block Resolve's UI. The window will float on top of Resolve.

IMPORTANT: Edit CURVEFLOW_PATH below to point to your CurveFlow install.
"""

import subprocess
import sys
import os

# ── EDIT THIS PATH to where you installed CurveFlow ──────────
# Examples:
#   Mac:     "/Applications/CurveFlow/main.py"
#   Windows: "C:\\CurveFlow\\main.py"
#   Dev:     "/Users/yourname/curveflow/main.py"
CURVEFLOW_PATH = os.path.expanduser("~/curveflow/main.py")
# ──────────────────────────────────────────────────────────────


def find_python():
    """Find the Python executable that has PySide6 installed."""
    # Try the venv inside the curveflow directory first
    curveflow_dir = os.path.dirname(CURVEFLOW_PATH)
    venv_candidates = [
        os.path.join(curveflow_dir, ".venv", "bin", "python3"),
        os.path.join(curveflow_dir, ".venv", "bin", "python"),
        os.path.join(curveflow_dir, "venv", "bin", "python3"),
        os.path.join(curveflow_dir, "venv", "bin", "python"),
        # Windows
        os.path.join(curveflow_dir, ".venv", "Scripts", "python.exe"),
        os.path.join(curveflow_dir, "venv", "Scripts", "python.exe"),
    ]
    for candidate in venv_candidates:
        if os.path.isfile(candidate):
            return candidate

    # Fall back to system Python
    return sys.executable


def main():
    if not os.path.isfile(CURVEFLOW_PATH):
        print(f"[CurveFlow] ERROR: Cannot find {CURVEFLOW_PATH}")
        print(f"[CurveFlow] Edit CURVEFLOW_PATH in this script to point to your install.")
        return

    python_exe = find_python()
    print(f"[CurveFlow] Launching: {python_exe} {CURVEFLOW_PATH}")

    # Launch as detached subprocess so it doesn't block Resolve
    subprocess.Popen(
        [python_exe, CURVEFLOW_PATH],
        cwd=os.path.dirname(CURVEFLOW_PATH),
        start_new_session=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    print("[CurveFlow] Started.")


main()
