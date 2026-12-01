"""
CurveFlow — core/bake.py
Baked (sampled) easing for physics-style curves that OVERSHOOT the 0-1 range
and therefore cannot be represented by a single cubic-bezier segment: elastic,
spring, and bounce. Instead of writing two handle offsets (see curve.py), these
curves are evaluated per-frame across the real keyframe span and written as a
dense sequence of keyframes ("displacement keyframes").

Design mirrors curve.py's split: pure normalized math here (easing functions on
t in [0,1] returning a value that may exceed [0,1]), with the Resolve-side
keyframe writing handled separately in resolve_bridge.py.

Easing math is implemented from the standard published formulas — Robert
Penner's elastic/bounce easing equations and the analytic solution of a damped
harmonic oscillator for spring. These predate and are independent of any
particular tool.
"""

from __future__ import annotations
import math
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Tuple, Optional


# ── Normalized easing functions: t in [0,1] -> value (may exceed [0,1]) ────────

def elastic_out(t: float, amplitude: float = 1.0, period: float = 0.3) -> float:
    """Penner elastic ease-out. Overshoots past 1 then rings down to 1.
    amplitude scales overshoot size; period controls oscillation wavelength."""
    if t <= 0.0:
        return 0.0
    if t >= 1.0:
        return 1.0
    p = period
    a = max(amplitude, 1.0)
    s = p / (2.0 * math.pi) * math.asin(1.0 / a)
    return a * math.pow(2.0, -10.0 * t) * math.sin((t - s) * (2.0 * math.pi) / p) + 1.0


def elastic_in(t: float, amplitude: float = 1.0, period: float = 0.3) -> float:
    """Penner elastic ease-in: mirror of elastic_out (undershoots near 0)."""
    return 1.0 - elastic_out(1.0 - t, amplitude, period)


def elastic_in_out(t: float, amplitude: float = 1.0, period: float = 0.3) -> float:
    """Elastic ease-in-out: elastic_in for first half, elastic_out for second."""
    if t < 0.5:
        return elastic_in(t * 2.0, amplitude, period) * 0.5
    return elastic_out(t * 2.0 - 1.0, amplitude, period) * 0.5 + 0.5


def bounce_out(t: float) -> float:
    """Penner bounce ease-out: successive decaying parabolic bounces up to 1."""
    n, d = 7.5625, 2.75
    if t < 1.0 / d:
        return n * t * t
    elif t < 2.0 / d:
        t -= 1.5 / d
        return n * t * t + 0.75
    elif t < 2.5 / d:
        t -= 2.25 / d
        return n * t * t + 0.9375
    else:
        t -= 2.625 / d
        return n * t * t + 0.984375


def bounce_in(t: float) -> float:
    return 1.0 - bounce_out(1.0 - t)


def bounce_in_out(t: float) -> float:
    if t < 0.5:
        return bounce_in(t * 2.0) * 0.5
    return bounce_out(t * 2.0 - 1.0) * 0.5 + 0.5


def spring(t: float, stiffness: float = 100.0, damping: float = 10.0,
           mass: float = 1.0) -> float:
    """Damped harmonic oscillator, normalized so spring(0)=0 and it settles at 1.

    Analytic solution of  m*x'' + c*x' + k*x = 0  released from rest at x=-1
    (value starts at 0, target is 1). Underdamped rings and overshoots;
    critically/over-damped eases in without overshoot.
    """
    if t <= 0.0:
        return 0.0
    if t >= 1.0:
        return 1.0
    k = max(stiffness, 1e-6)
    c = max(damping, 0.0)
    m = max(mass, 1e-6)
    omega_n = math.sqrt(k / m)
    zeta = c / (2.0 * math.sqrt(k * m))
    tau = t * omega_n
    if zeta < 1.0:
        omega_d = omega_n * math.sqrt(1.0 - zeta * zeta)
        td = t * omega_d
        env = math.exp(-zeta * tau)
        return 1.0 - env * (math.cos(td) + (zeta / math.sqrt(1.0 - zeta * zeta)) * math.sin(td))
    else:
        env = math.exp(-tau)
        return 1.0 - env * (1.0 + tau)


# ── Registry: name -> function ────────────────────────────────────────────────

EASING_FUNCTIONS: Dict[str, Callable[..., float]] = {
    "elastic_out": elastic_out,
    "elastic_in": elastic_in,
    "elastic_in_out": elastic_in_out,
    "bounce_out": bounce_out,
    "bounce_in": bounce_in,
    "bounce_in_out": bounce_in_out,
    "spring": spring,
}


def eval_easing(fn_name: str, t: float, params: Optional[dict] = None) -> float:
    """Evaluate a registered easing function by name at normalized t."""
    fn = EASING_FUNCTIONS.get(fn_name)
    if fn is None:
        raise KeyError(f"Unknown easing function: {fn_name!r}")
    return fn(t, **(params or {}))


# ── Baking: sample an easing function across a real keyframe span ──────────────

@dataclass
class BakedCurve:
    """Per-frame (frame, value) samples ready to write as a keyframe sequence,
    plus the source parameters for reference/UI."""
    fn_name: str
    samples: List[Tuple[float, float]] = field(default_factory=list)
    params: dict = field(default_factory=dict)

    @property
    def frames(self) -> List[float]:
        return [f for f, _ in self.samples]

    @property
    def values(self) -> List[float]:
        return [v for _, v in self.samples]


def bake_span(
    fn_name: str,
    start_time: float,
    end_time: float,
    start_value: float,
    end_value: float,
    fps: float,
    params: Optional[dict] = None,
    density: int = 1,
) -> BakedCurve:
    """Sample `fn_name` across [start_time, end_time] and map its normalized
    output onto [start_value, end_value], returning per-frame keyframes.

    - One sample per frame (density>1 oversamples for sharper curves on slow fps).
    - Endpoints pinned EXACTLY to the originals.
    - Values may exceed [start_value, end_value] — that overshoot is the point.
    """
    dt = end_time - start_time
    dv = end_value - start_value
    if dt <= 0:
        return BakedCurve(fn_name=fn_name, samples=[(start_time, start_value)],
                          params=params or {})

    n_frames = max(1, int(round(dt))) * max(1, int(density))
    samples: List[Tuple[float, float]] = []
    for i in range(n_frames + 1):
        tn = i / n_frames
        frame = start_time + tn * dt
        yn = eval_easing(fn_name, tn, params)
        value = start_value + yn * dv
        samples.append((frame, value))

    samples[0] = (start_time, start_value)
    samples[-1] = (end_time, end_value)
    return BakedCurve(fn_name=fn_name, samples=samples, params=params or {})
