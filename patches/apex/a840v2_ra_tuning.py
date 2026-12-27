#!/usr/bin/env python3
"""Add opt-in A840v2 IR3 register-occupancy tuning and diagnostics.

The Mesa allocator already calculates a target wave occupancy from the actual
shader pressure and hardware limits. This patch exposes a conservative A840v2-
only experiment: lower that target (never raise it) to trade occupancy for a
larger per-shader register budget, which may reduce spilling on some workloads.
It is disabled by default, and compute shaders with control barriers are never
modified because they require all workgroup waves to be resident concurrently.

Runtime controls:
  IR3_A840V2_RA_TARGET_WAVES=0  : existing Mesa automatic policy (default)
  IR3_A840V2_RA_TARGET_WAVES=N  : cap target occupancy at N waves (rounds up to
                                  the device wave granularity; never raises the
                                  original target)
  IR3_A840V2_RA_STATS=1         : log pressure / occupancy decisions

Run from the Mesa source root after the A8xx Gen8 patch stack.
"""
from __future__ import annotations

from pathlib import Path
import re
import sys

TARGET = Path("src/freedreno/ir3/ir3_ra.c")
MARKER = "APEX_A840V2_RA_OCCUPANCY_TUNING"
INCLUDE = '#include "util/u_debug.h"'
DEBUG_OPTIONS = r'''/* Cache debug environment settings once; shader compilation can be hot. */
DEBUG_GET_ONCE_NUM_OPTION(a840v2_ra_target_waves, "IR3_A840V2_RA_TARGET_WAVES", 0)
DEBUG_GET_ONCE_BOOL_OPTION(a840v2_ra_stats, "IR3_A840V2_RA_STATS", false)
'''
ANCHOR = "static unsigned\ncalc_target_full_pressure(struct ir3_shader_variant *v, unsigned pressure,\n                          unsigned limit)\n{"

HELPERS = r'''static bool
ir3_ra_is_a840v2(const struct ir3_compiler *compiler)
{
   return (compiler->dev_id->chip_id & UINT64_C(0xffffffff)) ==
          UINT64_C(0x44050a31);
}

/* A lower target wave count permits a shader to consume more registers before
 * spilling. Never raise Mesa's computed occupancy, and never reduce the
 * occupancy required by a compute workgroup barrier.
 */
static unsigned
ir3_a840v2_ra_target_waves(struct ir3_shader_variant *v,
                           unsigned target_waves, int64_t requested_waves)
{
   if (!ir3_ra_is_a840v2(v->compiler) || requested_waves <= 0 ||
       (mesa_shader_stage_is_compute(v->type) &&
        v->shader->nir->info.uses_control_barrier))
      return target_waves;

   const unsigned granularity = MAX2(1, v->compiler->info->wave_granularity);
   unsigned requested = MIN2((uint64_t)requested_waves,
                             (uint64_t)target_waves);
   requested = MAX2(requested, granularity);
   requested = DIV_ROUND_UP(requested, granularity) * granularity;

   return MIN2(target_waves, requested);
}

'''

REPLACEMENT = r'''static unsigned
calc_target_full_pressure(struct ir3_shader_variant *v, unsigned pressure,
                          unsigned limit)
{
'''


def fail(message: str) -> None:
    raise SystemExit(f"a840v2_ra_tuning.py: {message}")


def apply(source: str) -> str:
    updated = source
    already_patched = MARKER in source
    if (already_patched and "debug_get_option_a840v2_ra_target_waves" in source
            and "DEBUG_GET_ONCE_NUM_OPTION" in source
            and source.index("DEBUG_GET_ONCE_NUM_OPTION") > source.index('#include "ir3_shader.h"')):
        return source

    if not already_patched and source.count(ANCHOR) != 1:
        fail(f"expected exactly one IR3 register-pressure anchor, found {source.count(ANCHOR)}")

    if INCLUDE not in updated:
        include_anchor = '#include "ir3_ra.h"\n'
        if updated.count(include_anchor) != 1:
            fail("could not find the ir3_ra.h include anchor")
        updated = updated.replace(
            include_anchor,
            include_anchor + '#include <stdint.h>\n' + INCLUDE + "\n",
            1,
        )

    # Keep all headers together and put the cached-option definitions after them.
    if DEBUG_OPTIONS.strip() in updated:
        updated = updated.replace(DEBUG_OPTIONS, "", 1)
    include_tail = '#include "ir3_shader.h"\n'
    if updated.count(include_tail) != 1:
        fail("could not find the final IR3 header include for cached debug options")
    updated = updated.replace(include_tail, include_tail + "\n" + DEBUG_OPTIONS, 1)

    if not already_patched:
        updated = updated.replace(ANCHOR, HELPERS + "/* " + MARKER + " */\n\n" + ANCHOR, 1)

    old = '''   unsigned target_waves =
      MIN2(reg_independent_max_waves, reg_dependent_max_waves);

   while (target <= limit / (2 * 4) &&'''
    new = '''   unsigned target_waves =
      MIN2(reg_independent_max_waves, reg_dependent_max_waves);

   /* APEX_A840V2_RA_OCCUPANCY_TUNING: default 0 preserves Mesa's policy. */
   int64_t requested_waves = debug_get_option_a840v2_ra_target_waves();
   unsigned mesa_target_waves = target_waves;
   target_waves = ir3_a840v2_ra_target_waves(v, target_waves, requested_waves);

   while (target <= limit / (2 * 4) &&'''
    if updated.count(old) == 1:
        updated = updated.replace(old, new, 1)
    elif (already_patched
          and "int64_t requested_waves = debug_get_option_a840v2_ra_target_waves();" in updated
          and "debug_get_option_a840v2_ra_stats()" in updated):
        pass
    elif already_patched:
        updated, wave_count = re.subn(
            r'int64_t requested_waves\s*=\s*debug_get_num_option\("IR3_A840V2_RA_TARGET_WAVES", 0\);',
            'int64_t requested_waves = debug_get_option_a840v2_ra_target_waves();',
            updated,
            count=1,
        )
        stats_count = updated.count('debug_get_bool_option("IR3_A840V2_RA_STATS", false)')
        if wave_count != 1 or stats_count != 1:
            fail("could not identify the prior uncached A840v2 RA option reads")
        updated = updated.replace(
            'debug_get_bool_option("IR3_A840V2_RA_STATS", false)',
            'debug_get_option_a840v2_ra_stats()',
            1,
        )
    else:
        fail(f"expected one target-wave anchor or a known legacy A840v2 block; found {updated.count(old)} anchors")

    old_return = '''   return (target - 1) * 2 * 4;
}'''
    new_return = '''   unsigned pressure_budget = (target - 1) * 2 * 4;

   if (ir3_ra_is_a840v2(v->compiler) &&
       debug_get_option_a840v2_ra_stats()) {
      mesa_logi("IR3_A840V2_RA: shader=%s stage=%u pressure=%u regs=%u "
                "regfile=%u waves=%u->%u requested=%lld budget=%u/%u",
                v->name ? v->name : "<unnamed>", v->type, pressure, reg_count,
                v->compiler->reg_size_vec4, mesa_target_waves, target_waves,
                (long long)requested_waves, pressure_budget, limit);
   }

   return pressure_budget;
}'''
    # This return anchor is common in the source; constrain replacement to the
    # function body to avoid touching any other helper with the same return.
    start = updated.index(ANCHOR)
    end = updated.index("\nstatic void\nadd_pressure", start)
    body = updated[start:end]
    if body.count(old_return) == 1:
        body = body.replace(old_return, new_return, 1)
        updated = updated[:start] + body + updated[end:]
    elif not (already_patched and "unsigned pressure_budget = (target - 1) * 2 * 4;" in body
              and "return pressure_budget;" in body):
        fail(f"expected one return anchor in calc_target_full_pressure, found {body.count(old_return)}")

    if updated.count(MARKER) != 2:
        fail("marker count mismatch after insertion")
    if updated.count('DEBUG_GET_ONCE_NUM_OPTION(a840v2_ra_target_waves, "IR3_A840V2_RA_TARGET_WAVES", 0)') != 1:
        fail("cached runtime occupancy option is not unique")
    if updated.count('DEBUG_GET_ONCE_BOOL_OPTION(a840v2_ra_stats, "IR3_A840V2_RA_STATS", false)') != 1:
        fail("cached runtime statistics option is not unique")
    return updated


def main() -> None:
    if not TARGET.is_file():
        fail(f"{TARGET} missing; run this script from the Mesa source root")
    source = TARGET.read_text()
    updated = apply(source)
    if updated == source:
        print("A840v2 IR3 RA tuning: already applied")
        return
    TARGET.write_text(updated)
    print("A840v2 IR3 RA tuning: added A840v2-only opt-in occupancy control and RA statistics")


if __name__ == "__main__":
    main()
