#!/usr/bin/env python3
"""Fail the A840v2 build unless device and compiler tuning are present.

This is a source-level guard, not a hardware validation test. It checks the
exact three-slice device entry and the A840v2-only IR3 experiments after all
APEX patch scripts have run.
"""
from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import sys

DEVICE_TABLE = Path("src/freedreno/common/freedreno_devices.py")
IR3_COMPILER = Path("src/freedreno/ir3/ir3_compiler.c")
IR3_RA = Path("src/freedreno/ir3/ir3_ra.c")
AUTOTUNE = Path("src/freedreno/vulkan/tu_autotune.cc")
CHIP_ID = 0xFFFF44050A31


def name_of(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = name_of(node.value)
        return f"{parent}.{node.attr}" if parent else node.attr
    return None


def find_target_calls(tree: ast.AST) -> list[ast.Call]:
    found: list[ast.Call] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or name_of(node.func) != "add_gpus" or not node.args:
            continue
        ids = node.args[0]
        if not isinstance(ids, (ast.List, ast.Tuple)):
            continue
        for item in ids.elts:
            if not isinstance(item, ast.Call) or name_of(item.func) != "GPUId":
                continue
            for keyword in item.keywords:
                if keyword.arg == "chip_id":
                    try:
                        if ast.literal_eval(keyword.value) == CHIP_ID:
                            found.append(node)
                    except (ValueError, TypeError):
                        pass
    return found


def read_required(path: Path) -> str:
    if not path.is_file():
        raise RuntimeError(f"missing required Mesa source: {path}")
    return path.read_text()


def env_enabled(name: str, default: bool = True) -> bool:
    value = os.environ.get(name)
    if value is None or value == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def verify(path: Path = DEVICE_TABLE, source_root: Path = Path(".")) -> dict[str, object]:
    if not path.is_file():
        raise RuntimeError(f"missing Mesa device table: {path}")
    try:
        tree = ast.parse(path.read_text(), filename=str(path))
    except SyntaxError as exc:
        raise RuntimeError(f"Mesa device table does not parse: {exc}") from exc

    matches = find_target_calls(tree)
    if len(matches) != 1:
        raise RuntimeError(f"expected exactly one A840v2 KGSL entry (0x{CHIP_ID:012X}), found {len(matches)}")

    call = matches[0]
    expression = ast.unparse(call)
    required = {
        "A8XX family": "CHIP.A8XX",
        "Gen2 hardware properties": "a8xx_gen2",
        "large VPC cache profile": "a8xx_vpc_cache_lg",
        "18 MiB GMEM": "gmem_size=18 * 1024 * 1024",
        "six CCUs": "num_ccu=6",
        "three slices": "num_slices=3",
        "wave granularity": "wave_granularity=2",
    }
    missing = [label for label, fragment in required.items() if fragment not in expression]
    if missing:
        raise RuntimeError("A840v2 profile mismatch: " + ", ".join(missing))
    if "cs_shared_mem_size=32 * 1024" in expression:
        shared_mem_kib = 32
    elif "cs_shared_mem_size=64 * 1024" in expression:
        shared_mem_kib = 64
    else:
        raise RuntimeError("A840v2 profile mismatch: shared-memory size must be explicit 32 or 64 KiB")

    root = source_root
    compiler = read_required(root / IR3_COMPILER)
    include_ir3_experiment = env_enabled("INCLUDE_IR3_EXPERIMENT", True)
    compiler_checks = {
        "A840v2 IR3 hardware profile ID and tuning values": (
            "case 0x44050A31: /* Adreno 840v2 (KGSL) */\n"
            "        return (struct ir3_gpu_profile){70, 20, 16, true};"
        ),
    }
    if include_ir3_experiment:
        compiler_checks["A840v2 delay experiment is opt-in"] = (
            'debug_get_bool_option("IR3_A840V2_EXPERIMENTAL_DELAYS", false)'
        )
    compiler_missing = [label for label, token in compiler_checks.items() if token not in compiler]
    if compiler_missing:
        raise RuntimeError("A840v2 IR3 compiler profile mismatch: " + ", ".join(compiler_missing))

    ra = read_required(root / IR3_RA)
    ra_checks = {
        "A840v2 RA experiment marker": "APEX_A840V2_RA_OCCUPANCY_TUNING",
        "RA target waves cached option": 'DEBUG_GET_ONCE_NUM_OPTION(a840v2_ra_target_waves, "IR3_A840V2_RA_TARGET_WAVES", 0)',
        "RA statistics cached option": 'DEBUG_GET_ONCE_BOOL_OPTION(a840v2_ra_stats, "IR3_A840V2_RA_STATS", false)',
        "control-barrier safety guard": "v->shader->nir->info.uses_control_barrier",
    }
    ra_missing = [label for label, token in ra_checks.items() if token not in ra]
    if ra_missing:
        raise RuntimeError("A840v2 IR3 RA tuning missing: " + ", ".join(ra_missing))

    autotune = read_required(root / AUTOTUNE)
    profiled_autotune_enabled = env_enabled("PROFILED_AUTOTUNE", True)
    has_profiled_autotune = "APEX_A840V2_PROFILED_AUTOTUNE" in autotune
    if profiled_autotune_enabled and not has_profiled_autotune:
        raise RuntimeError("A840v2 GMEM/SYSMEM autotune override missing while PROFILED_AUTOTUNE is enabled")

    return {
        "chip_id": f"0x{CHIP_ID:012X}",
        "gpu_family": "A8XX",
        "gmem_mib": 18,
        "ccu_count": 6,
        "slice_count": 3,
        "wave_granularity": 2,
        "compute_shared_memory_kib": shared_mem_kib,
        "ir3_a840v2_profile": "verified",
        "ir3_ra_occupancy_experiment": "present-opt-in",
        "ir3_ra_barrier_guard": "present",
        "gmem_sysmem_autotune": (
            "present-a840v2-default-with-overrides" if has_profiled_autotune else "not-requested"
        ),
        "status": "source-profile-verified",
    }


def main() -> None:
    try:
        summary = verify()
    except (RuntimeError, OSError) as exc:
        print(f"A840v2 source verification FAILED: {exc}", file=sys.stderr)
        raise SystemExit(1)
    print("A840v2 source profile verified: " + json.dumps(summary, sort_keys=True))


if __name__ == "__main__":
    main()
