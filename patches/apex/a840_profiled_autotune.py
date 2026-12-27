#!/usr/bin/env python3
"""Enable measured GMEM/SYSMEM profiling by default on the 3-slice Adreno A840 only.

This keeps all explicit user / drirc overrides intact and leaves every other GPU unchanged.
Run from the Mesa source root. Idempotent and fail-closed on source drift.
"""
from pathlib import Path
import sys

TARGET = Path("src/freedreno/vulkan/tu_autotune.cc")
MARKER = "APEX_A840V2_PROFILED_AUTOTUNE"
ANCHOR = "      if (!algo_strv.empty()) {"
INSERT = '''      /* APEX_A840V2_PROFILED_AUTOTUNE
       * The generic bandwidth estimator is the default for other GPUs. On the
       * three-slice A840, prefer per-render-pass GPU timestamp profiling so
       * GMEM/SYSMEM selection can adapt to measured workload costs. An explicit
       * TU_AUTOTUNE_ALGO or drirc value remains authoritative.
       */
      if (algo_strv.empty() &&
          (device->physical_device->dev_id.chip_id & 0xffffffffull) == 0x44050a31ull) {
         algo = algorithm::PROFILED;
         if (TU_DEBUG(STARTUP))
            mesa_logi("A840v2 APEX: defaulting GMEM/SYSMEM selection to profiled mode");
      }

'''

if not TARGET.is_file():
    sys.exit(f"{TARGET}: run this script from the Mesa source root")
src = TARGET.read_text()
if MARKER in src:
    print("APEX A840v2 profiled autotune: already applied")
    raise SystemExit(0)
if src.count(ANCHOR) != 1:
    sys.exit(f"APEX A840v2 profiled autotune: expected one insertion anchor, found {src.count(ANCHOR)}")
updated = src.replace(ANCHOR, INSERT + ANCHOR, 1)
if updated.count(MARKER) != 1 or updated.count("algo = algorithm::PROFILED;") < 1:
    sys.exit("APEX A840v2 profiled autotune: post-edit validation failed")
TARGET.write_text(updated)
print("APEX A840v2 profiled autotune: enabled for chip_id 0x44050a31; explicit overrides preserved")
