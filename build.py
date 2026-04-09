"""
CurveFlow — build.py
Package CurveFlow as a standalone .app (macOS) or .exe (Windows)
using PyInstaller. No Python installation needed by the end user.

Usage:
    python build.py          → Build for current platform
    python build.py --clean  → Clean build artifacts first

Requirements:
    pip install pyinstaller

The output goes to dist/CurveFlow.app (Mac) or dist/CurveFlow.exe (Win).
"""

import subprocess
import sys
import os
import shutil
import platform


APP_NAME = "CurveFlow"
ENTRY_POINT = "main.py"
ICON_MAC = "assets/icon.icns"      # create these later
ICON_WIN = "assets/icon.ico"


def clean():
    """Remove previous build artifacts."""
    for folder in ["build", "dist", f"{APP_NAME}.spec"]:
        if os.path.isdir(folder):
            shutil.rmtree(folder)
            print(f"  Removed {folder}/")
        elif os.path.isfile(folder):
            os.remove(folder)
            print(f"  Removed {folder}")


def build():
    system = platform.system()
    print(f"Building {APP_NAME} for {system}...")
    print()

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--name", APP_NAME,
        "--windowed",               # no console window
        "--onedir",                 # folder bundle (faster startup than --onefile)
        "--noconfirm",              # overwrite without asking
        "--add-data", f"presets{os.pathsep}presets",  # include default presets
    ]

    # Platform-specific icon
    if system == "Darwin" and os.path.exists(ICON_MAC):
        cmd.extend(["--icon", ICON_MAC])
    elif system == "Windows" and os.path.exists(ICON_WIN):
        cmd.extend(["--icon", ICON_WIN])

    # Hidden imports that PyInstaller might miss
    cmd.extend([
        "--hidden-import", "PySide6.QtWidgets",
        "--hidden-import", "PySide6.QtCore",
        "--hidden-import", "PySide6.QtGui",
    ])

    # Exclude heavy unused Qt modules to reduce size
    cmd.extend([
        "--exclude-module", "PySide6.QtWebEngine",
        "--exclude-module", "PySide6.QtWebEngineWidgets",
        "--exclude-module", "PySide6.Qt3DCore",
        "--exclude-module", "PySide6.QtMultimedia",
        "--exclude-module", "PySide6.QtQuick",
        "--exclude-module", "PySide6.QtQml",
    ])

    cmd.append(ENTRY_POINT)

    print(f"  Command: {' '.join(cmd)}")
    print()

    result = subprocess.run(cmd)

    if result.returncode == 0:
        if system == "Darwin":
            app_path = f"dist/{APP_NAME}.app"
            print()
            print(f"  Build successful!")
            print(f"  App:  {app_path}")
            print(f"  Size: {_dir_size(app_path):.1f} MB")
            print()
            print(f"  To distribute:")
            print(f"    1. Test: open dist/{APP_NAME}.app")
            print(f"    2. Zip:  cd dist && zip -r {APP_NAME}-mac.zip {APP_NAME}.app")
            print(f"    3. Upload the .zip to Gumroad / itch.io / GitHub Releases")
        elif system == "Windows":
            exe_path = f"dist/{APP_NAME}/{APP_NAME}.exe"
            print()
            print(f"  Build successful!")
            print(f"  Exe:  {exe_path}")
            print(f"  Size: {_dir_size(f'dist/{APP_NAME}'):.1f} MB")
            print()
            print(f"  To distribute:")
            print(f"    1. Test: run dist\\{APP_NAME}\\{APP_NAME}.exe")
            print(f"    2. Zip the dist\\{APP_NAME} folder")
            print(f"    3. Upload the .zip to Gumroad / itch.io / GitHub Releases")
    else:
        print(f"  Build FAILED (exit code {result.returncode})")
        sys.exit(1)


def _dir_size(path):
    """Get directory size in MB."""
    total = 0
    for dirpath, dirnames, filenames in os.walk(path):
        for f in filenames:
            fp = os.path.join(dirpath, f)
            total += os.path.getsize(fp)
    return total / (1024 * 1024)


def main():
    if "--clean" in sys.argv:
        print("Cleaning...")
        clean()
        print()

    # Make sure PyInstaller is installed
    try:
        import PyInstaller
    except ImportError:
        print("PyInstaller not found. Installing...")
        subprocess.run([sys.executable, "-m", "pip", "install", "pyinstaller"])

    build()


if __name__ == "__main__":
    main()
