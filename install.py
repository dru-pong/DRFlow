#!/usr/bin/env python3
"""
CurveFlow — Installer
Copies the launcher script into Resolve's Fusion Scripts folder
so CurveFlow appears in Workspace > Scripts > CurveFlow_Launch.

Usage:
    python install.py           → Install
    python install.py --remove  → Uninstall
"""

import os
import sys
import shutil
import platform


def get_scripts_folder():
    """Get the Fusion Comp scripts folder for the current platform."""
    system = platform.system()
    if system == "Darwin":
        return os.path.expanduser(
            "~/Library/Application Support/Blackmagic Design/"
            "DaVinci Resolve/Fusion/Scripts/Comp"
        )
    elif system == "Windows":
        appdata = os.environ.get("APPDATA", "")
        return os.path.join(
            appdata, "Blackmagic Design", "DaVinci Resolve",
            "Fusion", "Scripts", "Comp"
        )
    else:
        return os.path.expanduser(
            "~/.local/share/DaVinciResolve/Fusion/Scripts/Comp"
        )


def get_curveflow_dir():
    """Get the directory where this install.py lives (= curveflow project root)."""
    return os.path.dirname(os.path.abspath(__file__))


def install():
    scripts_folder = get_scripts_folder()
    curveflow_dir = get_curveflow_dir()
    main_py = os.path.join(curveflow_dir, "main.py")
    launcher_src = os.path.join(curveflow_dir, "CurveFlow_Launch.py")
    launcher_dst = os.path.join(scripts_folder, "CurveFlow_Launch.py")

    # Ensure scripts folder exists
    os.makedirs(scripts_folder, exist_ok=True)

    # Read the launcher template and inject the correct path
    with open(launcher_src, "r") as f:
        content = f.read()

    # Replace the placeholder path with the actual path
    content = content.replace(
        'CURVEFLOW_PATH = os.path.expanduser("~/curveflow/main.py")',
        f'CURVEFLOW_PATH = {repr(main_py)}'
    )

    # Write to Resolve's scripts folder
    with open(launcher_dst, "w") as f:
        f.write(content)

    print("=" * 55)
    print("  CurveFlow installed!")
    print("=" * 55)
    print()
    print(f"  Launcher: {launcher_dst}")
    print(f"  Points to: {main_py}")
    print()
    print("  In DaVinci Resolve:")
    print("    1. Go to the Fusion page")
    print("    2. Click Workspace > Scripts > CurveFlow_Launch")
    print("    3. CurveFlow will open on top of Resolve")
    print()
    print("  If it doesn't appear, restart Resolve.")
    print("  (Resolve scans the Scripts folder on startup)")


def uninstall():
    scripts_folder = get_scripts_folder()
    launcher = os.path.join(scripts_folder, "CurveFlow_Launch.py")

    if os.path.exists(launcher):
        os.remove(launcher)
        print(f"Removed: {launcher}")
        print("CurveFlow uninstalled. Restart Resolve to update the menu.")
    else:
        print(f"Not found: {launcher}")
        print("Nothing to uninstall.")


def main():
    if "--remove" in sys.argv or "--uninstall" in sys.argv:
        uninstall()
    else:
        install()


if __name__ == "__main__":
    main()
