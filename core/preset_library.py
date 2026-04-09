"""
CurveFlow — core/preset_library.py
Manages the user's curve preset library: load, save, add, remove, 
rename, import, export. Persists as JSON.
"""

from __future__ import annotations
import json
import os
import shutil
from pathlib import Path
from typing import List, Optional

from .curve import CurvePreset, BUILTIN_PRESETS


def _default_library_path() -> Path:
    """Platform-appropriate config directory for CurveFlow."""
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA", "~"))
    elif os.name == "posix" and "darwin" in os.uname().sysname.lower():
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "CurveFlow" / "presets.json"


class PresetLibrary:
    """In-memory preset library backed by a JSON file."""

    def __init__(self, path: Optional[Path] = None):
        self.path = path or _default_library_path()
        self.presets: List[CurvePreset] = []
        self._load()

    # ── Persistence ──────────────────────────────────────────

    def _load(self):
        """Load presets from disk, or initialize with builtins."""
        if self.path.exists():
            try:
                with open(self.path, "r") as f:
                    data = json.load(f)
                self.presets = [CurvePreset.from_dict(d) for d in data]
                return
            except (json.JSONDecodeError, KeyError, TypeError):
                pass  # fall through to defaults
        # First run: seed with builtins
        self.presets = list(BUILTIN_PRESETS)
        self._save()

    def _save(self):
        """Persist current presets to disk."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "w") as f:
            json.dump([p.to_dict() for p in self.presets], f, indent=2)

    # ── CRUD ─────────────────────────────────────────────────

    def add(self, preset: CurvePreset) -> int:
        """Add a preset and return its index."""
        self.presets.append(preset)
        self._save()
        return len(self.presets) - 1

    def remove(self, index: int):
        """Remove preset by index."""
        if 0 <= index < len(self.presets):
            self.presets.pop(index)
            self._save()

    def rename(self, index: int, new_name: str):
        """Rename preset at index."""
        if 0 <= index < len(self.presets):
            self.presets[index].name = new_name
            self._save()

    def update(self, index: int, preset: CurvePreset):
        """Replace preset at index."""
        if 0 <= index < len(self.presets):
            self.presets[index] = preset
            self._save()

    def reorder(self, old_index: int, new_index: int):
        """Move preset from old_index to new_index."""
        if 0 <= old_index < len(self.presets) and 0 <= new_index < len(self.presets):
            p = self.presets.pop(old_index)
            self.presets.insert(new_index, p)
            self._save()

    def get(self, index: int) -> Optional[CurvePreset]:
        """Get preset by index."""
        if 0 <= index < len(self.presets):
            return self.presets[index]
        return None

    def clear(self):
        """Remove all presets."""
        self.presets.clear()
        self._save()

    def reset_to_defaults(self):
        """Reset library to built-in presets."""
        self.presets = list(BUILTIN_PRESETS)
        self._save()

    # ── Import / Export ──────────────────────────────────────

    def export_to_file(self, export_path: str | Path):
        """Export current library to a standalone JSON file."""
        export_path = Path(export_path)
        with open(export_path, "w") as f:
            json.dump([p.to_dict() for p in self.presets], f, indent=2)

    def import_from_file(
        self, import_path: str | Path, replace: bool = False
    ) -> List[CurvePreset]:
        """Import presets from a JSON file.
        If replace=True, replaces the entire library.
        If replace=False, appends to existing library.
        Returns the list of imported presets.
        """
        import_path = Path(import_path)
        with open(import_path, "r") as f:
            data = json.load(f)

        imported = [CurvePreset.from_dict(d) for d in data]

        if replace:
            self.presets = imported
        else:
            self.presets.extend(imported)

        self._save()
        return imported

    def import_selective(
        self, import_path: str | Path, indices: List[int]
    ) -> List[CurvePreset]:
        """Import only specific presets from a file by their indices.
        This matches Flowy's behavior where you can select/deselect 
        which curves to import from a pack."""
        import_path = Path(import_path)
        with open(import_path, "r") as f:
            data = json.load(f)

        all_presets = [CurvePreset.from_dict(d) for d in data]
        selected = [all_presets[i] for i in indices if 0 <= i < len(all_presets)]
        self.presets.extend(selected)
        self._save()
        return selected

    @staticmethod
    def peek_file(import_path: str | Path) -> List[CurvePreset]:
        """Read a preset file without importing — for preview in the 
        import dialog so users can see curves before committing."""
        import_path = Path(import_path)
        with open(import_path, "r") as f:
            data = json.load(f)
        return [CurvePreset.from_dict(d) for d in data]

    # ── Convenience ──────────────────────────────────────────

    def __len__(self) -> int:
        return len(self.presets)

    def __iter__(self):
        return iter(self.presets)

    def __getitem__(self, index: int) -> CurvePreset:
        return self.presets[index]
