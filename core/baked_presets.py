"""
CurveFlow — core/baked_presets.py
Built-in baked-easing presets (elastic / spring / bounce). Unlike bezier
CurvePresets (curve.py) which are 4 handle numbers, a baked preset names an
easing function from bake.py plus its parameters. These are applied by
resolve_bridge.apply_baked_to_multiple_splines, not the bezier handle path.
"""

from __future__ import annotations
from dataclasses import dataclass, field, asdict
from typing import Dict, List


@dataclass
class BakedPreset:
    """A named baked-easing preset: which function, and its parameters.

    `library` groups presets for the UI (elastic / spring / bounce), mirroring
    how MFlow tabs them — but the definitions and math are CurveFlow's own.
    """
    name: str
    fn_name: str                       # key into bake.EASING_FUNCTIONS
    library: str                       # "elastic" | "spring" | "bounce"
    params: Dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "BakedPreset":
        return cls(
            name=d["name"],
            fn_name=d["fn_name"],
            library=d.get("library", ""),
            params=dict(d.get("params", {})),
        )


# ── Built-in baked presets ────────────────────────────────────────────────────
# Param ranges chosen from the standard formulas for a sensible spread of feel.
# amplitude>1 = bigger overshoot; smaller period = more/faster oscillations;
# for spring, lower damping relative to stiffness = more ringing.

BUILTIN_BAKED_PRESETS: List[BakedPreset] = [
    # Elastic — overshoot + ring, at the settle end (out) or the launch end (in)
    BakedPreset("Elastic Out (gentle)", "elastic_out", "elastic", {"amplitude": 1.0, "period": 0.4}),
    BakedPreset("Elastic Out (snappy)", "elastic_out", "elastic", {"amplitude": 1.2, "period": 0.2}),
    BakedPreset("Elastic Out (loose)",  "elastic_out", "elastic", {"amplitude": 1.8, "period": 0.5}),
    BakedPreset("Rubber Band",          "elastic_out", "elastic", {"amplitude": 2.2, "period": 0.35}),
    BakedPreset("Elastic In (gentle)",  "elastic_in",  "elastic", {"amplitude": 1.0, "period": 0.4}),
    BakedPreset("Elastic In Out",       "elastic_in_out", "elastic", {"amplitude": 1.2, "period": 0.35}),

    # Spring — physical damped oscillator; feel set by stiffness/damping
    BakedPreset("Spring (tight)",   "spring", "spring", {"stiffness": 220.0, "damping": 12.0, "mass": 1.0}),
    BakedPreset("Spring (bouncy)",  "spring", "spring", {"stiffness": 180.0, "damping": 6.0,  "mass": 1.0}),
    BakedPreset("Spring (heavy)",   "spring", "spring", {"stiffness": 120.0, "damping": 10.0, "mass": 2.0}),
    BakedPreset("Spring (settle)",  "spring", "spring", {"stiffness": 90.0,  "damping": 26.0, "mass": 1.0}),  # no overshoot

    # Bounce — decaying parabolic bounces (parameterless Penner form)
    BakedPreset("Bounce Out",    "bounce_out",    "bounce", {}),
    BakedPreset("Bounce In",     "bounce_in",     "bounce", {}),
    BakedPreset("Bounce In Out", "bounce_in_out", "bounce", {}),
]


def presets_by_library() -> Dict[str, List[BakedPreset]]:
    """Group built-in presets by library name, for tabbed UI display."""
    out: Dict[str, List[BakedPreset]] = {}
    for p in BUILTIN_BAKED_PRESETS:
        out.setdefault(p.library, []).append(p)
    return out


def get_baked_preset(name: str) -> BakedPreset:
    """Look up a built-in baked preset by display name."""
    for p in BUILTIN_BAKED_PRESETS:
        if p.name == name:
            return p
    raise KeyError(f"No baked preset named {name!r}")
