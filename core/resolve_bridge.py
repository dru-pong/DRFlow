"""
CurveFlow — core/resolve_bridge.py
Bridge to DaVinci Resolve's Fusion scripting API.
Handles connecting to Resolve, reading keyframes from selected tools,
and writing bezier curve presets onto splines.

KEY API NOTES:
─────────────
- BezierSpline: Used for 1D parameters (Size, Blend, Angle, etc.)
  GetKeyFrames() returns: {frame: {1: value, 'RH': {1: dt, 2: dv}, 'LH': {1: dt, 2: dv}}}
  OR simpler: {frame: value} when no handles are set (linear keys).

- PolyPath: Used for 2D point parameters (Center, Pivot).
  These are DISPLACEMENT splines (0→1 along a path). They work differently —
  the spline controls timing along the path, not the path shape itself.
  We handle these by reading the underlying displacement BezierSpline.

- To get the actual spline modifier tool from an Input:
  spline_tool = input.GetConnectedOutput().GetTool()

- Python dicts from Lua tables use 1-based integer keys.
"""

from __future__ import annotations
import sys
import os
from dataclasses import dataclass
from typing import List, Dict, Optional, Tuple, Any
from pprint import pformat

from .curve import CurvePreset, map_curve_to_keyframes, extract_preset_from_handles


# ── Connection ───────────────────────────────────────────────

def _setup_resolve_path():
    """Add Resolve scripting modules to sys.path if not already there."""
    paths_to_try = []
    if sys.platform == "win32":
        api = os.environ.get(
            "RESOLVE_SCRIPT_API",
            r"C:\ProgramData\Blackmagic Design\DaVinci Resolve\Support\Developer\Scripting"
        )
        paths_to_try.append(os.path.join(api, "Modules"))
    elif sys.platform == "darwin":
        api = os.environ.get(
            "RESOLVE_SCRIPT_API",
            "/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting"
        )
        paths_to_try.append(os.path.join(api, "Modules"))
    else:
        api = os.environ.get("RESOLVE_SCRIPT_API", "/opt/resolve/Developer/Scripting")
        paths_to_try.append(os.path.join(api, "Modules"))

    for p in paths_to_try:
        if p not in sys.path:
            sys.path.insert(0, p)


def connect_to_resolve():
    """Connect to a running DaVinci Resolve instance.
    Returns (resolve, fusion) or raises ConnectionError."""
    _setup_resolve_path()
    try:
        import DaVinciResolveScript as dvr_script
    except ImportError:
        raise ConnectionError(
            "Cannot import DaVinciResolveScript. "
            "Make sure DaVinci Resolve is installed and RESOLVE_SCRIPT_API is set."
        )
    resolve = dvr_script.scriptapp("Resolve")
    if resolve is None:
        raise ConnectionError(
            "Cannot connect to DaVinci Resolve. Make sure it is running "
            "and scripting is enabled (Preferences > System > General > "
            "External scripting using: Local)."
        )
    fusion = resolve.Fusion()
    if fusion is None:
        raise ConnectionError("Connected to Resolve but cannot access Fusion.")
    return resolve, fusion


def get_current_comp(fusion):
    """Get the currently open Fusion composition."""
    comp = fusion.GetCurrentComp()
    if comp is None:
        raise RuntimeError("No Fusion composition is currently open. "
                           "Open a clip in the Fusion page first.")
    return comp


# ── Edit page targeting ──────────────────────────────────────
# On the Edit/Cut page there is no Fusion node selection. We take the Fusion
# clip (Text+ etc.) under the timeline playhead and scan its whole comp.
# Verified time mapping:
#   comp_frame = COMPN_GlobalStart + (timeline_playhead_frame - item.GetStart())

EDIT_PAGES = ("edit", "cut")

# Modifier tools also appear in a comp's tool list. They are reached through
# the inputs they drive, so a whole-comp scan skips them as starting points.
MODIFIER_REG_IDS = {
    "BezierSpline", "PolyPath", "XYPath", "CubicSpline",
    "NaturalCubicSpline", "LUTBezier",
}


def _timecode_to_frame(tc, fps_setting):
    """Convert a timeline timecode string to an absolute frame number.
    Handles drop-frame timecode (';' separator) for 29.97 and 59.94."""
    try:
        fps = int(round(float(fps_setting)))
        drop_frame = ";" in tc
        h, m, s, f = [int(x) for x in tc.replace(";", ":").split(":")]
    except Exception:
        return None
    frames = ((h * 60 + m) * 60 + s) * fps + f
    if drop_frame and fps in (30, 60):
        drop = 2 if fps == 30 else 4
        total_minutes = h * 60 + m
        frames -= drop * (total_minutes - total_minutes // 10)
    return frames


def get_edit_page_item(resolve):
    """Return (timeline, item) for the video clip under the playhead.
    item is None when the playhead is over an empty spot."""
    proj = resolve.GetProjectManager().GetCurrentProject()
    if proj is None:
        raise RuntimeError("No project is open.")
    tl = proj.GetCurrentTimeline()
    if tl is None:
        raise RuntimeError("No timeline is open.")
    return tl, tl.GetCurrentVideoItem()


def get_edit_page_target(resolve, debug: bool = False):
    """Find the Fusion clip under the timeline playhead.
    Returns (timeline_item, comp, comp_time)."""
    tl, item = get_edit_page_item(resolve)
    if item is None:
        raise RuntimeError("Put the playhead over a Text+ or Fusion clip.")

    name = item.GetName()
    if item.GetFusionCompCount() < 1:
        raise RuntimeError(f"'{name}' has no Fusion comp. Use a Text+ or Fusion clip.")

    comp = item.GetFusionCompByIndex(1)
    if comp is None:
        raise RuntimeError(f"Could not open the Fusion comp of '{name}'.")

    playhead = _timecode_to_frame(tl.GetCurrentTimecode(), tl.GetSetting("timelineFrameRate"))
    global_start = comp.GetAttrs().get("COMPN_GlobalStart")

    if playhead is None or global_start is None:
        comp_time = float(comp.CurrentTime)
    else:
        comp_time = float(global_start) + (playhead - item.GetStart())

    if debug:
        print(f"  [EDIT] clip='{name}' playhead={playhead} item_start={item.GetStart()} "
              f"global_start={global_start} comp_time={comp_time}")

    return item, comp, comp_time


def get_comp_animated_inputs(comp, debug: bool = False) -> List["SplineInfo"]:
    """Scan every real tool in a comp, not just selected ones.
    Used on the Edit page, where nothing is selected in a node view."""
    all_tools = comp.GetToolList(False) or {}
    tools = {
        k: t for k, t in all_tools.items()
        if t.GetAttrs("TOOLS_RegID") not in MODIFIER_REG_IDS
    }
    return get_animated_inputs(comp, debug=debug, tools=tools)


# ── Keyframe data structures ────────────────────────────────

@dataclass
class KeyframeData:
    """Parsed keyframe with time, value, and optional handles."""
    time: float
    value: float
    lh: Optional[Tuple[float, float]] = None  # (time_offset, val_offset)
    rh: Optional[Tuple[float, float]] = None  # (time_offset, val_offset)


@dataclass
class SplineInfo:
    """A single animated parameter's spline data."""
    tool_name: str
    input_name: str
    input_id: str        # the actual input ID string for reconnection
    input_ref: Any       # the Fusion Input object
    spline_tool: Any     # the BezierSpline/PolyPath tool object
    keyframes: List[KeyframeData]
    spline_type: str     # "BezierSpline" or "PolyPath"
    raw_kf_data: dict    # raw GetKeyFrames() output for debugging
    preserve_geometry: bool = False  # polyline morph-timing: keep geometry block verbatim


# ── Reading keyframes ────────────────────────────────────────

def is_point_geometry_spline(kf_dict: dict) -> bool:
    """True if this BezierSpline drives polyline POINT GEOMETRY (X/Y/tangents)
    rather than a scalar value. Such tables carry a non-numeric structural key
    (e.g. 'Value' holding {'Points': ..., '__ctor': 'Polyline'}) and must NOT be
    parsed or baked as scalar keyframes — doing so crashes on the mixed-type key
    sort and, if written back, corrupts the path geometry."""
    for k, v in kf_dict.items():
        if not isinstance(k, (int, float)):
            return True
        if isinstance(v, dict) and ("Points" in v or v.get("__ctor") == "Polyline"):
            return True
    return False


def has_animated_scalar(kf_dict: dict) -> bool:
    """True if the spline carries a scalar progress track — i.e. >=2 numeric
    frame keys. A polyline point-geometry spline that ALSO has this is a
    morph-timing spline: the scalar drives how fast the shape morphs, and we
    CAN bake/ease it (leaving the geometry block untouched)."""
    numeric = [k for k in kf_dict.keys() if isinstance(k, (int, float))]
    return len(numeric) >= 2


def _parse_bezier_keyframes(kf_dict: dict) -> List[KeyframeData]:
    """Parse a BezierSpline's GetKeyFrames() output.

    Fusion can return two formats:
      Simple:  {0.0: 0.5, 30.0: 1.0}           — linear keys, no handles
      Full:    {0.0: {1: 0.5, 'RH': {1: dt, 2: dv}}, ...}  — with handles
    """
    keyframes = []
    numeric_frames = [k for k in kf_dict.keys() if isinstance(k, (int, float))]
    for frame_time in sorted(numeric_frames):
        kf_data = kf_dict[frame_time]

        if isinstance(kf_data, dict):
            value = kf_data.get(1, 0.0)
            lh_raw = kf_data.get("LH", None)
            rh_raw = kf_data.get("RH", None)
            lh = (lh_raw[1], lh_raw[2]) if lh_raw and 1 in lh_raw and 2 in lh_raw else None
            rh = (rh_raw[1], rh_raw[2]) if rh_raw and 1 in rh_raw and 2 in rh_raw else None
        else:
            value = float(kf_data)
            lh = None
            rh = None

        keyframes.append(KeyframeData(
            time=float(frame_time),
            value=value,
            lh=lh,
            rh=rh,
        ))
    return keyframes


def get_animated_inputs(comp, debug: bool = False, tools=None) -> List[SplineInfo]:
    """Find all animated inputs on the currently selected tool(s).

    For PolyPath (Center/Pivot): we look for the child displacement
    BezierSpline that controls timing along the path.
    """
    if tools is None:
        tools = comp.GetToolList(True)  # selected only
        if not tools:
            raise RuntimeError("No tools selected in Fusion. Select a tool first.")

    splines = []

    for idx, tool in tools.items():
        tool_name = tool.GetAttrs("TOOLS_Name")
        inputs = tool.GetInputList()

        for inp_idx, inp in inputs.items():
            connected = inp.GetConnectedOutput()
            if connected is None:
                continue

            spline_tool = connected.GetTool()
            if spline_tool is None:
                continue

            reg_id = spline_tool.GetAttrs("TOOLS_RegID")
            _is_polyline_progress = False  # set below; must exist for all branches

            if debug:
                print(f"  [DEBUG] {tool_name}.{inp.Name} connected to {reg_id}")

            if reg_id == "BezierSpline":
                kf_dict = spline_tool.GetKeyFrames()
                if not kf_dict:
                    continue

                # Polyline point-geometry splines (animated path shape) are NOT
                # scalar value curves — skip them so we neither crash on the
                # mixed-key sort nor corrupt the path by baking scalars over it.
                if is_point_geometry_spline(kf_dict):
                    if has_animated_scalar(kf_dict):
                        # Morph-timing spline: geometry is static/animated but a
                        # scalar progress track drives morph SPEED — bakeable.
                        _is_polyline_progress = True
                        if debug:
                            print(f"    {tool_name}.{getattr(inp, 'Name', inp_idx)} "
                                  f"— polyline morph-timing scalar (bakeable; geometry preserved)")
                    else:
                        if debug:
                            print(f"    Skipping {tool_name}.{getattr(inp, 'Name', inp_idx)} "
                                  f"— polyline geometry with no scalar track (can't bake as scalar)")
                        continue

                if debug:
                    print(f"    Raw keyframes: {pformat(kf_dict)}")

                keyframes = _parse_bezier_keyframes(kf_dict)
                if len(keyframes) < 2:
                    continue

                inp_name = getattr(inp, 'Name', str(inp_idx))
                inp_id = inp.ID if hasattr(inp, 'ID') else inp_name

                splines.append(SplineInfo(
                    tool_name=tool_name,
                    input_name=inp_name,
                    input_id=inp_id,
                    input_ref=inp,
                    spline_tool=spline_tool,
                    keyframes=keyframes,
                    spline_type="BezierSpline",
                    raw_kf_data=kf_dict,
                    preserve_geometry=_is_polyline_progress,
                ))

            elif reg_id == "PolyPath":
                if debug:
                    print(f"    PolyPath found — looking for Displacement child...")

                pp_inputs = spline_tool.GetInputList()
                disp_spline = None
                for pp_inp_idx, pp_inp in pp_inputs.items():
                    pp_inp_name = getattr(pp_inp, 'Name', '')
                    pp_inp_id = getattr(pp_inp, 'ID', '')
                    if debug:
                        print(f"      PolyPath input: {pp_inp_name} (ID: {pp_inp_id})")
                    if pp_inp_id == "Displacement" or pp_inp_name == "Displacement":
                        pp_connected = pp_inp.GetConnectedOutput()
                        if pp_connected:
                            disp_spline = pp_connected.GetTool()
                            if debug:
                                disp_type = disp_spline.GetAttrs("TOOLS_RegID") if disp_spline else "?"
                                print(f"      → Displacement connected to: {disp_type}")

                if disp_spline is None:
                    if debug:
                        print(f"      No Displacement BezierSpline found, skipping.")
                    continue

                disp_reg = disp_spline.GetAttrs("TOOLS_RegID")
                if disp_reg != "BezierSpline":
                    if debug:
                        print(f"      Displacement is {disp_reg}, not BezierSpline, skipping.")
                    continue

                kf_dict = disp_spline.GetKeyFrames()
                if not kf_dict:
                    continue

                if debug:
                    print(f"      Displacement keyframes: {pformat(kf_dict)}")

                keyframes = _parse_bezier_keyframes(kf_dict)
                if len(keyframes) < 2:
                    continue

                inp_name = getattr(inp, 'Name', str(inp_idx))
                inp_id = inp.ID if hasattr(inp, 'ID') else inp_name

                splines.append(SplineInfo(
                    tool_name=tool_name,
                    input_name=f"{inp_name} (displacement)",
                    input_id=inp_id,
                    input_ref=inp,
                    spline_tool=disp_spline,
                    keyframes=keyframes,
                    spline_type="PolyPath",
                    raw_kf_data=kf_dict,
                ))

    return splines


# ── Finding keyframe pairs ───────────────────────────────────

def find_pair_at_time(keyframes: List[KeyframeData], current_time: float) -> Optional[Tuple[int, int]]:
    """Find the keyframe pair that surrounds the given time.

    Returns (i_start, i_end) indices, or None if the time is
    outside the keyframe range.

    If the playhead is exactly on a keyframe:
      - If it's the first keyframe, return (0, 1)
      - If it's the last keyframe, return (n-2, n-1)
      - Otherwise, return the pair BEFORE the playhead (i-1, i)
        so the user can see the result of the curve they just shaped.
    """
    if len(keyframes) < 2:
        return None

    # Before first keyframe or after last
    if current_time < keyframes[0].time - 0.5:
        return None
    if current_time > keyframes[-1].time + 0.5:
        return None

    # Find which pair the playhead is in
    for i in range(len(keyframes) - 1):
        t_start = keyframes[i].time
        t_end = keyframes[i + 1].time

        # Playhead is between this pair (inclusive)
        if t_start - 0.5 <= current_time <= t_end + 0.5:
            return (i, i + 1)

    # Fallback: last pair
    return (len(keyframes) - 2, len(keyframes) - 1)


def find_all_pairs(keyframes: List[KeyframeData]) -> List[Tuple[int, int]]:
    """Return all consecutive keyframe pair indices."""
    return [(i, i + 1) for i in range(len(keyframes) - 1)]


# ── Applying curves ──────────────────────────────────────────

def apply_preset_to_pair(
    comp,
    spline_info: SplineInfo,
    preset: CurvePreset,
    i_start: int,
    i_end: int,
    debug: bool = False,
):
    """Apply a curve preset to a pair of keyframes on a spline.

    Strategy: Use SetKeyFrames() to rewrite the ENTIRE spline at once.
    The individual spline[time] = {...} syntax only works for creating
    new keyframes — it silently ignores handle updates on existing keys.
    SetKeyFrames() replaces the full keyframe table including handles.
    """
    kfs = spline_info.keyframes
    if i_start < 0 or i_end >= len(kfs) or i_start >= i_end:
        raise ValueError(f"Invalid keyframe indices: {i_start}, {i_end}")

    kf_start = kfs[i_start]
    kf_end = kfs[i_end]

    handles = map_curve_to_keyframes(
        preset,
        start_time=kf_start.time,
        end_time=kf_end.time,
        start_value=kf_start.value,
        end_value=kf_end.value,
    )

    if debug:
        print(f"    Applying to frames {kf_start.time}→{kf_end.time}, "
              f"values {kf_start.value}→{kf_end.value}")
        print(f"    Start RH: dt={handles['start_rh'][0]:.3f}, dv={handles['start_rh'][1]:.6f}")
        print(f"    End   LH: dt={handles['end_lh'][0]:.3f}, dv={handles['end_lh'][1]:.6f}")

    # Build the complete keyframe table from raw data, then modify handles
    raw = dict(spline_info.raw_kf_data)
    new_table = {}

    for frame_time, kf_data in raw.items():
        if isinstance(kf_data, dict):
            entry = dict(kf_data)
        else:
            entry = {1: float(kf_data)}

        ft = float(frame_time)

        # Update right handle of start keyframe
        if abs(ft - kf_start.time) < 0.001:
            rh_t, rh_v = handles["start_rh"]
            entry["RH"] = {1: rh_t, 2: rh_v}

        # Update left handle of end keyframe
        if abs(ft - kf_end.time) < 0.001:
            lh_t, lh_v = handles["end_lh"]
            entry["LH"] = {1: lh_t, 2: lh_v}

        new_table[ft] = entry

    if debug:
        print(f"    New table: {pformat(new_table)}")

    spline_info.spline_tool.SetKeyFrames(new_table)


def apply_preset_to_spline(
    comp,
    spline_info: SplineInfo,
    preset: CurvePreset,
    pairs: List[Tuple[int, int]],
    debug: bool = False,
):
    """Apply a curve preset to one or more keyframe pairs on a spline.

    Builds a new keyframe table with all modified handles, then writes it.

    For PolyPath displacement splines, Fusion silently rejects RH writes
    on the first keyframe when the full table is written at once. Workaround:
    write the first keyframe separately, then write the rest.
    """
    kfs = spline_info.keyframes

    # Start with a copy of the raw keyframe table. NON-NUMERIC keys (e.g. a
    # polyline 'Value'/Points geometry block) are not scalar frames — skip them
    # here so float(frame_time) can't throw, then carry them through verbatim so
    # the polyline shape is preserved while we only bend the scalar handles.
    raw = dict(spline_info.raw_kf_data)
    new_table = {}
    _geometry_keys = {}
    for frame_time, kf_data in raw.items():
        if not isinstance(frame_time, (int, float)):
            _geometry_keys[frame_time] = kf_data  # structural block — preserve
            continue
        if isinstance(kf_data, dict):
            new_table[float(frame_time)] = dict(kf_data)
        else:
            new_table[float(frame_time)] = {1: float(kf_data)}

    # Apply preset to each pair
    for i_start, i_end in pairs:
        if i_start < 0 or i_end >= len(kfs) or i_start >= i_end:
            continue

        kf_start = kfs[i_start]
        kf_end = kfs[i_end]

        handles = map_curve_to_keyframes(
            preset,
            start_time=kf_start.time,
            end_time=kf_end.time,
            start_value=kf_start.value,
            end_value=kf_end.value,
        )

        if debug:
            print(f"    Pair {kf_start.time}→{kf_end.time}: "
                  f"RH=({handles['start_rh'][0]:.2f}, {handles['start_rh'][1]:.4f})  "
                  f"LH=({handles['end_lh'][0]:.2f}, {handles['end_lh'][1]:.4f})")

        for ft in new_table:
            if abs(ft - kf_start.time) < 0.001:
                rh_t, rh_v = handles["start_rh"]
                new_table[ft]["RH"] = {1: rh_t, 2: rh_v}
            if abs(ft - kf_end.time) < 0.001:
                lh_t, lh_v = handles["end_lh"]
                new_table[ft]["LH"] = {1: lh_t, 2: lh_v}

    # Restore any preserved geometry blocks verbatim before writing.
    for gk, gv in _geometry_keys.items():
        new_table[gk] = gv

    if debug:
        print(f"    Writing full table: {pformat(new_table)}")

    if spline_info.spline_type == "PolyPath":
        # Fusion silently rejects RH writes on the first keyframe of a
        # displacement spline when written as part of the full table.
        # Strategy: write the full table first (sets everything except
        # the first keyframe's RH), then patch just the first keyframe
        # with a single-key SetKeyFrames() call which Fusion does accept.
        spline_info.spline_tool.SetKeyFrames(new_table)

        first_time = min(new_table.keys())
        first_entry = new_table[first_time]
        if "RH" in first_entry:
            if debug:
                print(f"    Patching first keyframe RH at frame {first_time}: {pformat(first_entry)}")
            spline_info.spline_tool.SetKeyFrames({first_time: first_entry})
    else:
        spline_info.spline_tool.SetKeyFrames(new_table)


def apply_preset_to_multiple_splines(
    comp,
    splines: List[SplineInfo],
    preset: CurvePreset,
    mode: str = "playhead",
    debug: bool = False,
    current_time: Optional[float] = None,
):
    """Apply a preset to splines based on the selected mode.

    Modes:
      "playhead" — only the keyframe pair surrounding the playhead
      "all"      — every consecutive keyframe pair
    """
    if current_time is None:
        current_time = comp.CurrentTime

    comp.Lock()
    try:
        for sp in splines:
            if debug:
                print(f"  Applying to {sp.tool_name}.{sp.input_name} ({sp.spline_type})")

            if mode == "all":
                pairs = find_all_pairs(sp.keyframes)
            else:
                # Default: playhead mode
                pair = find_pair_at_time(sp.keyframes, current_time)
                if pair is None:
                    if debug:
                        print(f"    Playhead at {current_time} is outside keyframe range, skipping")
                    continue
                pairs = [pair]

            if debug:
                print(f"    Mode={mode}, pairs={pairs}, playhead={current_time}")

            apply_preset_to_spline(comp, sp, preset, pairs, debug=debug)
    finally:
        comp.Unlock()


# ── Debug / introspection ────────────────────────────────────

def dump_tool_inputs(comp):
    """Debug helper: print ALL inputs on selected tools and their connection status."""
    tools = comp.GetToolList(True)
    if not tools:
        print("  No tools selected.")
        return

    for idx, tool in tools.items():
        tool_name = tool.GetAttrs("TOOLS_Name")
        reg_id = tool.GetAttrs("TOOLS_RegID")
        print(f"\n  Tool: {tool_name} (type: {reg_id})")
        print(f"  {'─' * 50}")

        inputs = tool.GetInputList()
        for inp_idx, inp in inputs.items():
            inp_name = getattr(inp, 'Name', '?')
            inp_id = getattr(inp, 'ID', '?')
            connected = inp.GetConnectedOutput()
            if connected:
                mod_tool = connected.GetTool()
                mod_type = mod_tool.GetAttrs("TOOLS_RegID") if mod_tool else "?"
                kfs = mod_tool.GetKeyFrames() if mod_tool else {}
                n_kf = len(kfs) if kfs else 0
                print(f"    [{inp_idx}] {inp_name} (ID: {inp_id}) → {mod_type} ({n_kf} keyframes)")
                if kfs and n_kf <= 10:
                    for k, v in sorted(kfs.items()):
                        print(f"          frame {k}: {v}")
            else:
                pass


# ── High-level wrapper ───────────────────────────────────────

class ResolveBridge:
    """High-level wrapper managing the Resolve connection and operations."""

    def __init__(self):
        self.resolve = None
        self.fusion = None
        self.comp = None
        self._cached_splines: List[SplineInfo] = []
        self.debug: bool = False
        self.apply_mode: str = "playhead"  # "playhead" or "all"
        self.page: str = "fusion"
        self.edit_item = None
        self._edit_comp_time: Optional[float] = None

    def connect(self) -> bool:
        try:
            self.resolve, self.fusion = connect_to_resolve()
            return True
        except ConnectionError:
            return False

    @property
    def is_connected(self) -> bool:
        return self.resolve is not None and self.fusion is not None

    def current_page(self) -> str:
        """Ask Resolve which page is open and remember it."""
        try:
            page = self.resolve.GetCurrentPage()
        except Exception:
            page = None
        self.page = page or "fusion"
        return self.page

    @property
    def is_edit_mode(self) -> bool:
        return self.page in EDIT_PAGES

    def refresh_comp(self):
        """Pick the comp to work on: the open Fusion comp on the Fusion page,
        or the comp of the clip under the playhead on the Edit/Cut page."""
        if not self.is_connected:
            raise RuntimeError("Not connected to Resolve.")
        if self.current_page() in EDIT_PAGES:
            self.edit_item, self.comp, self._edit_comp_time = get_edit_page_target(
                self.resolve, debug=self.debug
            )
        else:
            self.edit_item = None
            self._edit_comp_time = None
            self.comp = get_current_comp(self.fusion)

    def current_comp_time(self) -> float:
        """Playhead time in comp frames. On the Edit page this is the
        converted timeline playhead; on the Fusion page it is comp.CurrentTime."""
        if self.page in EDIT_PAGES and self._edit_comp_time is not None:
            return self._edit_comp_time
        return self.comp.CurrentTime

    def _scan_current(self) -> List[SplineInfo]:
        """Scan the comp chosen by refresh_comp(). Call refresh_comp() first."""
        if self.page in EDIT_PAGES:
            return get_comp_animated_inputs(self.comp, debug=self.debug)
        return get_animated_inputs(self.comp, debug=self.debug)

    def get_selected_tool_names(self) -> List[str]:
        """Return names of currently selected tools (lightweight, no spline scan)."""
        if self.is_connected and self.current_page() in EDIT_PAGES:
            # Edit page: identify the clip under the playhead, so the GUI
            # rescans when the playhead moves onto a different clip.
            try:
                _tl, item = get_edit_page_item(self.resolve)
                if item is None:
                    return ["edit:none"]
                return [f"edit:{item.GetName()}@{item.GetStart()}"]
            except Exception:
                return ["edit:error"]
        if not self.is_connected:
            return []
        try:
            self.refresh_comp()
            tools = self.comp.GetToolList(True)
            if not tools:
                return []
            return [tools[idx].GetAttrs("TOOLS_Name") for idx in tools]
        except Exception:
            return []

    def get_selected_splines(self) -> List[SplineInfo]:
        """Scan the selected tool(s) for animated inputs and cache the results."""
        self.refresh_comp()
        self._cached_splines = self._scan_current()
        return self._cached_splines

    def dump_selected(self):
        """Debug: dump all inputs on selected tools."""
        self.refresh_comp()
        dump_tool_inputs(self.comp)

    def _refresh_spline_data(self):
        """Re-read keyframe data from Resolve for all cached splines.
        Keeps the same spline references but updates keyframe values
        so we never write stale handle data."""
        for sp in self._cached_splines:
            kf_dict = sp.spline_tool.GetKeyFrames()
            if kf_dict:
                sp.raw_kf_data = kf_dict
                sp.keyframes = _parse_bezier_keyframes(kf_dict)

    def scan_splines(self) -> List[SplineInfo]:
        """Scan selected tool(s) for animated inputs without applying anything.
        Updates the cache and returns the discovered splines."""
        if not self.is_connected:
            return []
        try:
            self.refresh_comp()
            self._cached_splines = self._scan_current()
            return self._cached_splines
        except Exception as e:
            print(f"[CurveFlow] Error scanning splines: {e}")
            return []

    def apply_preset(self, preset: CurvePreset, splines: Optional[List[SplineInfo]] = None) -> bool:
        """Apply a preset using the current apply_mode.

        If splines is provided, applies only to those splines.
        Otherwise applies to all cached splines (re-scanning first).
        """
        if not self.is_connected:
            return False
        try:
            self.refresh_comp()
            if splines is None:
                # No filter — re-scan and apply to all
                self._cached_splines = self._scan_current()
                target_splines = self._cached_splines
            else:
                # Filtered — refresh keyframe data on the provided splines
                target_splines = splines
                for sp in target_splines:
                    kf_dict = sp.spline_tool.GetKeyFrames()
                    if kf_dict:
                        sp.raw_kf_data = kf_dict
                        sp.keyframes = _parse_bezier_keyframes(kf_dict)
            if not target_splines:
                return False
            apply_preset_to_multiple_splines(
                self.comp, target_splines, preset,
                mode=self.apply_mode, debug=self.debug,
                current_time=self.current_comp_time(),
            )
            return True
        except Exception as e:
            print(f"[CurveFlow] Error applying preset: {e}")
            import traceback; traceback.print_exc()
            return False

    def apply_to_pair(
        self, preset: CurvePreset, spline_idx: int, kf_start: int, kf_end: int
    ) -> bool:
        """Apply preset to a specific keyframe pair on a specific spline."""
        if not self.is_connected or not self._cached_splines:
            return False
        if spline_idx >= len(self._cached_splines):
            return False
        try:
            self.refresh_comp()
            self._refresh_spline_data()
            sp = self._cached_splines[spline_idx]
            comp_locked = self.comp
            comp_locked.Lock()
            try:
                apply_preset_to_pair(
                    comp_locked, sp, preset, kf_start, kf_end, debug=self.debug
                )
            finally:
                comp_locked.Unlock()
            return True
        except Exception as e:
            print(f"[CurveFlow] Error applying to pair: {e}")
            import traceback; traceback.print_exc()
            return False

    def extract_preset_at_playhead(
        self,
        splines: Optional[List[SplineInfo]] = None,
        name: str = "Copied",
    ) -> Optional[CurvePreset]:
        """Read the easing of the keyframe pair surrounding the playhead
        and return it as a CurvePreset (the inverse of apply_preset).

        If multiple splines are passed, uses the FIRST BezierSpline that
        has a valid pair under the playhead. PolyPath splines are skipped
        because their displacement easing rarely round-trips cleanly.

        Returns None if:
          - Not connected / no comp open
          - No animated splines on the selected tool(s)
          - Playhead is outside every spline's keyframe range
        """
        if not self.is_connected:
            return None
        try:
            self.refresh_comp()

            # Pick which splines to read from
            if splines is None:
                if not self._cached_splines:
                    self._cached_splines = self._scan_current()
                target_splines = self._cached_splines
            else:
                target_splines = splines

            if not target_splines:
                return None

            # Always re-read from Resolve so we never extract stale data
            for sp in target_splines:
                kf_dict = sp.spline_tool.GetKeyFrames()
                if kf_dict:
                    sp.raw_kf_data = kf_dict
                    sp.keyframes = _parse_bezier_keyframes(kf_dict)

            current_time = self.current_comp_time()

            # Prefer BezierSpline (1D); fall back to whatever has a pair
            ordered = (
                [s for s in target_splines if s.spline_type == "BezierSpline"]
                + [s for s in target_splines if s.spline_type != "BezierSpline"]
            )

            for sp in ordered:
                pair = find_pair_at_time(sp.keyframes, current_time)
                if pair is None:
                    continue
                i_start, i_end = pair
                kf_start = sp.keyframes[i_start]
                kf_end = sp.keyframes[i_end]
                preset = extract_preset_from_handles(
                    start_time=kf_start.time,
                    end_time=kf_end.time,
                    start_value=kf_start.value,
                    end_value=kf_end.value,
                    start_rh=kf_start.rh,
                    end_lh=kf_end.lh,
                    name=name,
                )
                if self.debug:
                    print(f"[CurveFlow] Extracted from {sp.tool_name}.{sp.input_name} "
                          f"frames {kf_start.time}→{kf_end.time}: "
                          f"P1=({preset.hx1:.3f},{preset.hy1:.3f}) "
                          f"P2=({preset.hx2:.3f},{preset.hy2:.3f})")
                return preset

            return None
        except Exception as e:
            print(f"[CurveFlow] Error extracting preset: {e}")
            import traceback; traceback.print_exc()
            return None


# ── Baked (displacement) keyframe easing ─────────────────────
# Physics curves (elastic/spring/bounce) overshoot and cannot be expressed as
# a single bezier segment, so instead of writing two handles we INSERT a dense
# per-frame keyframe sequence between the pair. Kept separate from the bezier
# apply_preset_* path because the semantics differ: bezier reshapes 2 existing
# keys non-destructively; baking replaces the in-between span with many keys.

from .bake import bake_span, BakedCurve  # noqa: E402


def get_comp_fps(comp, default: float = 24.0) -> float:
    """Read the comp's frame rate from Fusion prefs. Falls back to `default`."""
    try:
        rate = comp.GetPrefs("Comp.FrameFormat.Rate")
        if rate and float(rate) > 0:
            return float(rate)
    except Exception:
        pass
    return default


def apply_baked_to_spline(
    comp,
    spline_info: SplineInfo,
    fn_name: str,
    pairs: List[Tuple[int, int]],
    params: Optional[dict] = None,
    fps: Optional[float] = None,
    density: int = 1,
    debug: bool = False,
):
    """Bake `fn_name` into each keyframe pair on a spline as a dense sequence.

    Existing keyframes OUTSIDE the affected pairs are preserved. Within each
    pair, intermediate frames are replaced by the baked samples. The pair's own
    endpoints are re-pinned to their original values (bake_span guarantees this).
    """
    if fps is None:
        fps = get_comp_fps(comp)

    kfs = spline_info.keyframes

    # Start from the raw table, but as plain {frame: {1: value}} so baked
    # linear points don't inherit stale LH/RH handles from the originals.
    # NON-NUMERIC keys (e.g. a polyline 'Value'/Points geometry block) are NOT
    # scalar frames — skip them here, and (if this is a polyline morph-timing
    # spline) carry them through verbatim so the shape is never touched.
    raw = dict(spline_info.raw_kf_data)
    new_table: dict = {}
    for frame_time, kf_data in raw.items():
        if not isinstance(frame_time, (int, float)):
            continue  # structural key (geometry) — handled below, not as a frame
        if isinstance(kf_data, dict):
            new_table[float(frame_time)] = {1: kf_data.get(1, 0.0)}
        else:
            new_table[float(frame_time)] = {1: float(kf_data)}

    # Preserve polyline geometry (and any other structural blocks) byte-for-byte.
    if spline_info.preserve_geometry:
        for k, v in raw.items():
            if not isinstance(k, (int, float)):
                new_table[k] = v

    for i_start, i_end in pairs:
        if i_start < 0 or i_end >= len(kfs) or i_start >= i_end:
            continue
        kf_start = kfs[i_start]
        kf_end = kfs[i_end]

        baked = bake_span(
            fn_name,
            start_time=kf_start.time,
            end_time=kf_end.time,
            start_value=kf_start.value,
            end_value=kf_end.value,
            fps=fps,
            params=params,
            density=density,
        )

        if debug:
            peak = max(baked.values) if baked.values else 0.0
            print(f"    Baked {fn_name} {kf_start.time}->{kf_end.time}: "
                  f"{len(baked.samples)} keys, peak value {peak:.4f}")

        # Insert every baked sample (linear keys, no handles).
        for frame, value in baked.samples:
            new_table[float(frame)] = {1: value}

    if debug:
        print(f"    Writing baked table ({len(new_table)} keys)")

    # PolyPath displacement splines reject some writes in a single full-table
    # commit (same class of quirk the bezier path handles for the first-key RH).
    # Re-committing the whole table a second time reliably settles all keys.
    spline_info.spline_tool.SetKeyFrames(new_table)
    if spline_info.spline_type == "PolyPath":
        spline_info.spline_tool.SetKeyFrames(new_table)


def apply_baked_to_multiple_splines(
    comp,
    splines: List[SplineInfo],
    fn_name: str,
    mode: str = "playhead",
    params: Optional[dict] = None,
    density: int = 1,
    debug: bool = False,
    current_time: Optional[float] = None,
):
    """Bake `fn_name` onto splines. Mirrors apply_preset_to_multiple_splines:
      mode="playhead" — only the pair surrounding the playhead
      mode="all"      — every consecutive pair
    """
    if current_time is None:
        current_time = comp.CurrentTime
    fps = get_comp_fps(comp)

    comp.Lock()
    try:
        for sp in splines:
            if debug:
                print(f"  Baking {fn_name} onto {sp.tool_name}.{sp.input_name} ({sp.spline_type})")

            if mode == "all":
                pairs = find_all_pairs(sp.keyframes)
            else:
                pair = find_pair_at_time(sp.keyframes, current_time)
                if pair is None:
                    if debug:
                        print(f"    Playhead {current_time} outside keyframe range, skipping")
                    continue
                pairs = [pair]

            apply_baked_to_spline(comp, sp, fn_name, pairs,
                                  params=params, fps=fps, density=density, debug=debug)
    finally:
        comp.Unlock()
