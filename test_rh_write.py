#!/usr/bin/env python3
"""
Quick test: try different write methods for the displacement spline's
first keyframe RH handle that SetKeyFrames() silently ignores.
"""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core.resolve_bridge import connect_to_resolve, get_current_comp

resolve, fusion = connect_to_resolve()
comp = get_current_comp(fusion)

# Find the displacement spline
tools = comp.GetToolList(True)
disp_spline = None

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
        if reg_id == "PolyPath":
            pp_inputs = spline_tool.GetInputList()
            for pp_inp_idx, pp_inp in pp_inputs.items():
                pp_inp_id = getattr(pp_inp, 'ID', '')
                if pp_inp_id == "Displacement":
                    pp_connected = pp_inp.GetConnectedOutput()
                    if pp_connected:
                        disp_spline = pp_connected.GetTool()
                        print(f"Found displacement spline on {tool_name}")
                        break

if disp_spline is None:
    print("No displacement spline found. Select a tool with an animated PolyPath.")
    sys.exit(1)

# Read current state
print("\n=== BEFORE ===")
kf = disp_spline.GetKeyFrames()
for t, v in sorted(kf.items()):
    print(f"  frame {t}: {v}")

# ── Test 1: per-keyframe indexed write ──
print("\n=== TEST 1: disp_spline[0.0] = {...} ===")
try:
    disp_spline[0.0] = {1: 0.0, 'RH': {1: 30.0, 2: 0.5}}
    kf = disp_spline.GetKeyFrames()
    rh = kf[0.0].get('RH', None) if isinstance(kf[0.0], dict) else None
    print(f"  frame 0 RH after write: {rh}")
    if rh and abs(rh[1] - 30.0) < 0.1:
        print("  ✓ TEST 1 WORKED!")
    else:
        print("  ✗ TEST 1 failed — handle not updated")
except Exception as e:
    print(f"  ✗ TEST 1 error: {e}")

# ── Test 2: delete keyframe then recreate ──
print("\n=== TEST 2: delete + recreate ===")
try:
    # Save all keyframe data first
    kf_backup = disp_spline.GetKeyFrames()
    
    # Delete frame 0
    disp_spline.DeleteKeyFrame(0.0)
    
    # Recreate with our desired handles
    disp_spline.SetKeyFrames({
        0.0: {1: 0.0, 'RH': {1: 25.0, 2: 0.3}},
        57.0: kf_backup.get(57.0, {1: 1.0}),
    })
    
    kf = disp_spline.GetKeyFrames()
    rh = kf[0.0].get('RH', None) if isinstance(kf[0.0], dict) else None
    print(f"  frame 0 RH after delete+recreate: {rh}")
    if rh and abs(rh[1] - 25.0) < 0.1:
        print("  ✓ TEST 2 WORKED!")
    else:
        print("  ✗ TEST 2 failed — handle not updated")
except Exception as e:
    print(f"  ✗ TEST 2 error: {e}")

# ── Test 3: SetKeyFrames with only frame 0 ──
print("\n=== TEST 3: SetKeyFrames with only frame 0 ===")
try:
    disp_spline.SetKeyFrames({
        0.0: {1: 0.0, 'RH': {1: 20.0, 2: 0.7}},
    })
    
    kf = disp_spline.GetKeyFrames()
    rh = kf[0.0].get('RH', None) if isinstance(kf[0.0], dict) else None
    print(f"  frame 0 RH after single-key write: {rh}")
    if rh and abs(rh[1] - 20.0) < 0.1:
        print("  ✓ TEST 3 WORKED!")
    else:
        print("  ✗ TEST 3 failed — handle not updated")
except Exception as e:
    print(f"  ✗ TEST 3 error: {e}")

print("\n=== FINAL STATE ===")
kf = disp_spline.GetKeyFrames()
for t, v in sorted(kf.items()):
    print(f"  frame {t}: {v}")

print("\nDone. Check the Spline Editor to see if the first keyframe's RH moved.")
