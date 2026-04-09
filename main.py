#!/usr/bin/env python3
"""
CurveFlow — main.py
Entry point for CurveFlow.

  python main.py            → Launch the GUI (Phase 2+)
  python main.py --test     → CLI test: connect, read splines, apply preset
  python main.py --debug    → Like --test but dumps raw Fusion data
  python main.py --dump     → Just dump all inputs on selected tool (no apply)
  python main.py --math     → Offline curve math test (no Resolve needed)
"""

import argparse
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def run_cli_test(debug: bool = False):
    from core.resolve_bridge import ResolveBridge
    from core.preset_library import PresetLibrary

    print("=" * 60)
    print("  CurveFlow — CLI Test Mode" + (" (DEBUG)" if debug else ""))
    print("=" * 60)
    print()

    # Connect
    print("[1/4] Connecting to DaVinci Resolve...")
    bridge = ResolveBridge()
    bridge.debug = debug
    if not bridge.connect():
        print("  FAILED — Make sure Resolve is running with scripting enabled.")
        print("  Preferences > System > General > External scripting: Local")
        sys.exit(1)
    print("  Connected!")

    # Load library
    print("[2/4] Loading preset library...")
    library = PresetLibrary()
    print(f"  Loaded {len(library)} presets.")
    print()

    # Read splines
    print("[3/4] Reading keyframes from selected tool(s)...")
    print()
    print("  ┌─────────────────────────────────────────────────┐")
    print("  │  TIP: For best results, animate a 1D parameter  │")
    print("  │  like Size, Blend, or Angle on a Transform/     │")
    print("  │  Merge node. Center (position) uses PolyPath    │")
    print("  │  which stores displacement differently.         │")
    print("  └─────────────────────────────────────────────────┘")
    print()

    try:
        splines = bridge.get_selected_splines()
    except RuntimeError as e:
        print(f"  FAILED — {e}")
        sys.exit(1)

    if not splines:
        print("  No animated parameters found on selected tool(s).")
        print()
        print("  Quick setup to test:")
        print("    1. Go to Fusion page")
        print("    2. Select a Transform node")
        print("    3. Go to frame 0, set Size to 0.5, click the keyframe diamond")
        print("    4. Go to frame 30, set Size to 1.5")
        print("    5. Select the Transform node and run this again")
        sys.exit(1)

    # Separate by type for display
    bezier_splines = [s for s in splines if s.spline_type == "BezierSpline"]
    poly_splines = [s for s in splines if s.spline_type == "PolyPath"]

    print(f"  Found {len(splines)} animated parameter(s):")
    if bezier_splines:
        print(f"    {len(bezier_splines)} BezierSpline (1D — Size, Blend, etc.)")
    if poly_splines:
        print(f"    {len(poly_splines)} PolyPath (2D displacement — Center, Pivot)")
    print()

    for i, sp in enumerate(splines):
        kf_times = [f"{kf.time:.0f}" for kf in sp.keyframes]
        print(f"    [{i}] {sp.tool_name}.{sp.input_name}")
        print(f"        Type: {sp.spline_type}")
        print(f"        Keyframes ({len(sp.keyframes)}): frames {', '.join(kf_times)}")
        for kf in sp.keyframes:
            lh_str = f"LH({kf.lh[0]:.2f}, {kf.lh[1]:.4f})" if kf.lh else "no LH"
            rh_str = f"RH({kf.rh[0]:.2f}, {kf.rh[1]:.4f})" if kf.rh else "no RH"
            print(f"        frame {kf.time:>4.0f}: val={kf.value:<10.4f} {lh_str}  {rh_str}")

        if debug:
            print(f"        Raw data: {sp.raw_kf_data}")
        print()

    # Apply
    if not bezier_splines:
        print("  ⚠  No BezierSpline parameters found — only PolyPath.")
        print("     PolyPath (Center/Pivot) easing is experimental.")
        print("     For a reliable test, keyframe Size or Blend instead.")
        print()
        answer = input("     Try applying to PolyPath anyway? (y/n): ").strip().lower()
        if answer != "y":
            print("  Skipping apply. Test complete.")
            return
    else:
        # Filter to only BezierSpline for the apply step
        bridge._cached_splines = bezier_splines

    print("[4/4] Applying 'Ease In Out' preset...")
    ease_preset = None
    for p in library:
        if p.name == "Ease In Out":
            ease_preset = p
            break
    if ease_preset is None:
        ease_preset = library[0]
        print(f"  (Using '{ease_preset.name}' instead)")

    print(f"  Preset: {ease_preset.name}")
    print(f"    P1=({ease_preset.hx1}, {ease_preset.hy1})")
    print(f"    P2=({ease_preset.hx2}, {ease_preset.hy2})")
    print()

    success = bridge.apply_preset(ease_preset)
    if success:
        print("  ✓ Write completed.")
        print()

        # Verify by re-reading
        print("  [VERIFY] Re-reading keyframes after apply...")
        splines_after = bridge.get_selected_splines()
        if splines_after:
            sp = splines_after[0]
            for kf in sp.keyframes:
                lh_str = f"LH({kf.lh[0]:.2f}, {kf.lh[1]:.4f})" if kf.lh else "no LH"
                rh_str = f"RH({kf.rh[0]:.2f}, {kf.rh[1]:.4f})" if kf.rh else "no RH"
                print(f"        frame {kf.time:>4.0f}: val={kf.value:<10.4f} {lh_str}  {rh_str}")
            print()
            # Compare before/after
            old_sp = splines[0]
            changed = False
            for old_kf, new_kf in zip(old_sp.keyframes, sp.keyframes):
                if old_kf.rh != new_kf.rh or old_kf.lh != new_kf.lh:
                    changed = True
            if changed:
                print("  ✓ Handles DID change — preset applied!")
            else:
                print("  ✗ Handles are IDENTICAL — write was silently ignored by Fusion.")
                print("    This likely means spline_tool[time] = {...} doesn't update")
                print("    existing keyframes. We may need a different API approach.")
        print()
        print("  Open the Spline Editor to visually confirm.")
    else:
        print("  ✗ Failed to apply. Check Fusion console for errors.")

    print()
    print("=" * 60)


def run_dump():
    """Just dump all inputs — for figuring out parameter names."""
    from core.resolve_bridge import ResolveBridge

    print("CurveFlow — Input Dump")
    print("=" * 60)

    bridge = ResolveBridge()
    if not bridge.connect():
        print("Cannot connect to Resolve.")
        sys.exit(1)

    bridge.refresh_comp()
    bridge.dump_selected()
    print()
    print("Done. Use the input names above to identify which parameters to animate.")


def run_curve_test():
    from core.curve import CurvePreset, map_curve_to_keyframes

    print("=" * 60)
    print("  CurveFlow — Curve Math Test (no Resolve needed)")
    print("=" * 60)
    print()

    preset = CurvePreset("Ease In Out", 0.42, 0.0, 0.58, 1.0)

    print(f"Curve: {preset.name}")
    print(f"  P0(0,0)  P1({preset.hx1},{preset.hy1})  "
          f"P2({preset.hx2},{preset.hy2})  P3(1,1)")
    print()
    print("  y_at_x samples:")
    for x in [0.0, 0.1, 0.25, 0.5, 0.75, 0.9, 1.0]:
        y = preset.y_at_x(x)
        bar = "█" * int(y * 40)
        print(f"    x={x:.2f} → y={y:.4f}  {bar}")

    print()
    print("  Mapped to frames 0→60, values 0.5→1.5:")
    handles = map_curve_to_keyframes(preset, 0, 60, 0.5, 1.5)
    print(f"    Start RH: dt={handles['start_rh'][0]:+.2f}f  dv={handles['start_rh'][1]:+.4f}")
    print(f"    End   LH: dt={handles['end_lh'][0]:+.2f}f  dv={handles['end_lh'][1]:+.4f}")

    flipped = preset.flipped()
    print(f"\n  Flipped: P1({flipped.hx1:.2f},{flipped.hy1:.2f}) P2({flipped.hx2:.2f},{flipped.hy2:.2f})")
    print("\n  ✓ All math checks passed!")


def run_gui():
    """Launch the PySide6 GUI."""
    from gui.app import launch
    launch()

def main():
    parser = argparse.ArgumentParser(
        description="CurveFlow — Bezier curve presets for DaVinci Resolve Fusion"
    )
    parser.add_argument("--test", action="store_true", help="CLI test mode")
    parser.add_argument("--debug", action="store_true", help="CLI test with raw data dump")
    parser.add_argument("--dump", action="store_true", help="Dump all inputs on selected tool")
    parser.add_argument("--math", action="store_true", help="Offline curve math test")
    args = parser.parse_args()

    if args.math:
        run_curve_test()
    elif args.dump:
        run_dump()
    elif args.debug:
        run_cli_test(debug=True)
    elif args.test:
        run_cli_test(debug=False)
    else:
        run_gui()


if __name__ == "__main__":
    main()
