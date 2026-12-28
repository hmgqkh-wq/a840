#!/usr/bin/env python3
"""Fail-closed verification of the A840 diagnostic patch matrix."""
from pathlib import Path
import sys

VARIANTS = {
    "full": {
        "mesh": True, "wave32": True, "cube_fix": True,
        "bindless_fix": True, "vbo_alias": True, "shuffle": True,
    },
    "no-shuffle": {
        "mesh": True, "wave32": True, "cube_fix": True,
        "bindless_fix": True, "vbo_alias": True, "shuffle": False,
    },
    "no-subgroup": {
        "mesh": True, "wave32": False, "cube_fix": True,
        "bindless_fix": True, "vbo_alias": True, "shuffle": False,
    },
    "no-vbo-alias": {
        "mesh": True, "wave32": True, "cube_fix": True,
        "bindless_fix": True, "vbo_alias": False, "shuffle": True,
    },
    "base-no-gen8": {
        "mesh": False, "wave32": False, "cube_fix": False,
        "bindless_fix": False, "vbo_alias": False, "shuffle": False,
    },
}

if len(sys.argv) != 2 or sys.argv[1] not in VARIANTS:
    sys.exit("usage: verify_a840_variant.py {full|no-shuffle|no-subgroup|no-vbo-alias|base-no-gen8}")

root = Path("src/freedreno")
checks = {
    "mesh": (root / "vulkan/tu_mesh.cc").is_file()
        and "tu_mesh.cc" in (root / "vulkan/meson.build").read_text(),
    "wave32": "HALF_SUBGROUP_SIZE 32" in (root / "ir3/ir3_lower_subgroups.c").read_text(),
    "cube_fix": "cube_coord_hang_quirk = True" in (root / "common/freedreno_devices.py").read_text(),
    "bindless_fix": "SP_GFX_BINDLESS_INVALIDATE" in (root / "vulkan/tu_cmd_buffer.h").read_text(),
    "vbo_alias": "kgsl_bo_create_alias" in (root / "vulkan/tu_knl_kgsl.cc").read_text()
        and "alias_handle" in (root / "vulkan/tu_knl_kgsl.cc").read_text(),
    "shuffle": "make_shuffle_mixed" in (root / "ir3/ir3_lower_subgroups.c").read_text(),
}
expected = VARIANTS[sys.argv[1]]
errors = [f"{name}: expected {expected[name]}, found {checks[name]}"
          for name in expected if checks[name] != expected[name]]

# Verify the exact A840 KGSL profile as part of every matrix leg.
profile = (root / "common/freedreno_devices.py").read_text()
if 'GPUId(chip_id=0xffff44050A31, name="Adreno (TM) 840")' not in profile:
    errors.append("A840 KGSL profile 0xffff44050A31 is missing")

if errors:
    print("A840 diagnostic variant verification FAILED:", file=sys.stderr)
    for error in errors:
        print(f" - {error}", file=sys.stderr)
    sys.exit(1)

print(f"A840 diagnostic variant '{sys.argv[1]}' verified:")
for name in expected:
    print(f" - {name}: {'ON' if checks[name] else 'OFF'}")
