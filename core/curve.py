"""
CurveFlow — core/curve.py
Bezier curve data model and math for animation curve presets.

A preset curve is defined in normalized 0-1 space:
  P0 = (0, 0)  — start (fixed)
  P1 = (hx1, hy1) — right handle of start keyframe
  P2 = (hx2, hy2) — left handle of end keyframe  
  P3 = (1, 1)  — end (fixed)

When applied to real keyframes, these normalized values get
mapped to the actual time range and value range of the selection.
"""

from __future__ import annotations
import json
import math
from dataclasses import dataclass, field, asdict
from typing import List, Tuple, Optional


@dataclass
class CurvePreset:
    """A single bezier easing curve stored in normalized 0-1 space."""
    name: str
    # Right handle of start point (controls ease-out)
    hx1: float = 0.25
    hy1: float = 0.0
    # Left handle of end point (controls ease-in)
    hx2: float = 0.75
    hy2: float = 1.0

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> CurvePreset:
        return cls(
            name=d["name"],
            hx1=d.get("hx1", 0.25),
            hy1=d.get("hy1", 0.0),
            hx2=d.get("hx2", 0.75),
            hy2=d.get("hy2", 1.0),
        )

    @property
    def control_points(self) -> Tuple[Tuple[float,float], ...]:
        """Return the 4 control points (P0, P1, P2, P3) in 0-1 space."""
        return (
            (0.0, 0.0),
            (self.hx1, self.hy1),
            (self.hx2, self.hy2),
            (1.0, 1.0),
        )

    def evaluate(self, t: float) -> Tuple[float, float]:
        """Evaluate the cubic bezier at parameter t ∈ [0,1].
        Returns (x, y) in normalized space."""
        p0, p1, p2, p3 = self.control_points
        mt = 1.0 - t
        mt2 = mt * mt
        mt3 = mt2 * mt
        t2 = t * t
        t3 = t2 * t
        x = mt3*p0[0] + 3*mt2*t*p1[0] + 3*mt*t2*p2[0] + t3*p3[0]
        y = mt3*p0[1] + 3*mt2*t*p1[1] + 3*mt*t2*p2[1] + t3*p3[1]
        return (x, y)

    def sample(self, n: int = 64) -> List[Tuple[float, float]]:
        """Sample the curve at n evenly-spaced t values for drawing."""
        return [self.evaluate(i / (n - 1)) for i in range(n)]

    def y_at_x(self, target_x: float, iterations: int = 20) -> float:
        """Find y for a given x using Newton's method on the bezier.
        This is the core function for mapping time → value.
        
        CSS-style cubic-bezier: given a normalized x (time progress),
        returns the corresponding y (value progress).
        """
        target_x = max(0.0, min(1.0, target_x))
        if target_x <= 0.0:
            return 0.0
        if target_x >= 1.0:
            return 1.0

        # Newton's method to find t where bezier_x(t) == target_x
        t = target_x  # initial guess
        for _ in range(iterations):
            x, _ = self.evaluate(t)
            dx = self._dx_dt(t)
            if abs(dx) < 1e-10:
                break
            t -= (x - target_x) / dx
            t = max(0.0, min(1.0, t))

        _, y = self.evaluate(t)
        return y

    def _dx_dt(self, t: float) -> float:
        """First derivative of x with respect to t."""
        p0, p1, p2, p3 = self.control_points
        mt = 1.0 - t
        return (
            3 * mt * mt * (p1[0] - p0[0])
            + 6 * mt * t * (p2[0] - p1[0])
            + 3 * t * t * (p3[0] - p2[0])
        )

    def flipped(self) -> CurvePreset:
        """Return a new preset with the curve flipped (reversed direction).
        Swaps start↔end so ease-in becomes ease-out and vice versa."""
        return CurvePreset(
            name=f"{self.name} (flipped)",
            hx1=1.0 - self.hx2,
            hy1=1.0 - self.hy2,
            hx2=1.0 - self.hx1,
            hy2=1.0 - self.hy1,
        )

    def mirrored_vertical(self) -> CurvePreset:
        """Mirror the curve vertically (flip values, keep timing)."""
        return CurvePreset(
            name=f"{self.name} (v-mirror)",
            hx1=self.hx1,
            hy1=1.0 - self.hy1,
            hx2=self.hx2,
            hy2=1.0 - self.hy2,
        )

    def mirrored_horizontal(self) -> CurvePreset:
        """Mirror the curve horizontally (flip timing, keep values)."""
        return CurvePreset(
            name=f"{self.name} (h-mirror)",
            hx1=1.0 - self.hx2,
            hy1=self.hy2,
            hx2=1.0 - self.hx1,
            hy2=self.hy1,
        )


# ── Built-in preset curves ──────────────────────────────────────

BUILTIN_PRESETS = [
    CurvePreset("Linear",          0.0,  0.0,  1.0,  1.0),
    CurvePreset("Ease In",         0.42, 0.0,  1.0,  1.0),
    CurvePreset("Ease Out",        0.0,  0.0,  0.58, 1.0),
    CurvePreset("Ease In Out",     0.42, 0.0,  0.58, 1.0),
    CurvePreset("Ease In Cubic",   0.55, 0.055,0.675,0.19),
    CurvePreset("Ease Out Cubic",  0.215,0.61, 0.355,1.0),
    CurvePreset("Ease In Out Cubic",0.645,0.045,0.355,1.0),
    CurvePreset("Ease In Back",    0.6, -0.28, 0.735,0.045),
    CurvePreset("Ease Out Back",   0.175,0.885,0.32, 1.275),
    CurvePreset("Ease In Out Back",0.68, -0.55, 0.265,1.55),
    CurvePreset("Snap",            0.0,  0.0,  0.0,  1.0),
    CurvePreset("Anticipate",      0.6, -0.3,  0.4,  1.3),
]


def map_curve_to_keyframes(
    preset: CurvePreset,
    start_time: float,
    end_time: float,
    start_value: float,
    end_value: float,
) -> dict:
    """Convert a normalized preset into Fusion handle OFFSETS.
    
    Normalized curve space:
        P0 = (0, 0)             → start keyframe
        P1 = (hx1, hy1)        → right handle of start (controls ease-out)
        P2 = (hx2, hy2)        → left handle of end (controls ease-in)
        P3 = (1, 1)            → end keyframe
    
    Fusion's BezierSpline handle format:
        RH = {1: time_offset, 2: value_offset}  — offset FROM the keyframe
        LH = {1: time_offset, 2: value_offset}  — offset FROM the keyframe
    
    So for the START keyframe's right handle:
        The handle is at absolute position (start_time + hx1*dt, start_value + hy1*dv)
        The OFFSET from the keyframe is (+hx1*dt, +hy1*dv)
    
    For the END keyframe's left handle:
        The handle is at absolute position (start_time + hx2*dt, start_value + hy2*dv)
        The OFFSET from the END keyframe is (hx2*dt - dt, hy2*dv - dv)
        Which simplifies to ((hx2-1)*dt, (hy2-1)*dv)
    """
    dt = end_time - start_time
    dv = end_value - start_value

    # Right handle of start keyframe: offset from start point
    # Handle absolute pos = (start_time + hx1*dt, start_value + hy1*dv)
    # Offset from start   = (hx1*dt, hy1*dv)
    rh_time = preset.hx1 * dt
    rh_value = preset.hy1 * dv

    # Left handle of end keyframe: offset from end point
    # Handle absolute pos = (start_time + hx2*dt, start_value + hy2*dv)
    # Offset from end     = (start_time + hx2*dt - end_time, start_value + hy2*dv - end_value)
    #                      = ((hx2 - 1) * dt, (hy2 - 1) * dv)
    lh_time = (preset.hx2 - 1.0) * dt
    lh_value = (preset.hy2 - 1.0) * dv

    # Safety: RH time offset must point forward (≥ 0),
    # LH time offset must point backward (≤ 0).
    # Violations create looping splines that corrupt Fusion nodes.
    rh_time = max(0.0, rh_time)
    lh_time = min(0.0, lh_time)

    return {
        "start_rh": (rh_time, rh_value),
        "end_lh": (lh_time, lh_value),
    }
