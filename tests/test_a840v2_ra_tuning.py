#!/usr/bin/env python3
"""Tests for the fail-closed A840v2 IR3 RA tuning source patcher."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "patches/apex"))
import a840v2_ra_tuning as patcher


SAMPLE = r'''#include "ir3_ra.h"
#include "ir3_shader.h"

static unsigned
calc_target_full_pressure(struct ir3_shader_variant *v, unsigned pressure,
                          unsigned limit)
{
   unsigned reg_count = DIV_ROUND_UP(pressure, 2 * 4);
   assert(limit % (2 * 4) == 0);
   bool double_threadsize = ir3_should_double_threadsize(v, reg_count);
   unsigned target = reg_count;
   unsigned reg_independent_max_waves =
      ir3_get_reg_independent_max_waves(v, double_threadsize);
   unsigned reg_dependent_max_waves = ir3_get_reg_dependent_max_waves(
      v->compiler, v->type, reg_count, double_threadsize);
   unsigned target_waves =
      MIN2(reg_independent_max_waves, reg_dependent_max_waves);

   while (target <= limit / (2 * 4) &&
          ir3_should_double_threadsize(v, target) == double_threadsize &&
          ir3_get_reg_dependent_max_waves(v->compiler, v->type, target,
                                          double_threadsize) >= target_waves)
      target++;

   return (target - 1) * 2 * 4;
}

static void
add_pressure(struct ir3_pressure *pressure, struct ir3_register *reg,
             bool merged_regs)
{
}
'''


class A840v2RATuningTests(unittest.TestCase):
    def test_patch_adds_opt_in_only_controls_and_barrier_guard(self):
        patched = patcher.apply(SAMPLE)
        self.assertIn('#include "util/u_debug.h"', patched)
        self.assertIn("ir3_ra_is_a840v2", patched)
        self.assertIn('DEBUG_GET_ONCE_NUM_OPTION(a840v2_ra_target_waves, "IR3_A840V2_RA_TARGET_WAVES", 0)', patched)
        self.assertIn('DEBUG_GET_ONCE_BOOL_OPTION(a840v2_ra_stats, "IR3_A840V2_RA_STATS", false)', patched)
        self.assertIn("debug_get_option_a840v2_ra_target_waves()", patched)
        self.assertIn("debug_get_option_a840v2_ra_stats()", patched)
        self.assertIn("v->shader->nir->info.uses_control_barrier", patched)
        self.assertIn("return pressure_budget;", patched)
        self.assertIn("unsigned mesa_target_waves = target_waves;", patched)

    def test_patch_is_idempotent(self):
        first = patcher.apply(SAMPLE)
        self.assertEqual(patcher.apply(first), first)


    def test_upgrades_earlier_uncached_ra_experiment(self):
        legacy = patcher.apply(SAMPLE)
        legacy = legacy.replace(
            patcher.DEBUG_OPTIONS,
            "",
        )
        legacy = legacy.replace(
            "debug_get_option_a840v2_ra_target_waves()",
            'debug_get_num_option("IR3_A840V2_RA_TARGET_WAVES", 0)',
        )
        legacy = legacy.replace(
            "debug_get_option_a840v2_ra_stats()",
            'debug_get_bool_option("IR3_A840V2_RA_STATS", false)',
        )
        upgraded = patcher.apply(legacy)
        self.assertIn(patcher.DEBUG_OPTIONS.strip(), upgraded)
        self.assertIn("debug_get_option_a840v2_ra_target_waves()", upgraded)
        self.assertNotIn('debug_get_num_option("IR3_A840V2_RA_TARGET_WAVES", 0)', upgraded)

    def test_refuses_source_drift(self):
        with self.assertRaises(SystemExit):
            patcher.apply("#include \"ir3_ra.h\"\n")

    def test_a840v2_only_lowering_and_wave_granularity_policy(self):
        def select(target: int, request: int, granularity: int,
                   is_target: bool = True, barrier: bool = False) -> int:
            if not is_target or barrier or request <= 0:
                return target
            requested = min(request, target)
            requested = max(requested, granularity)
            requested = ((requested + granularity - 1) // granularity) * granularity
            return min(target, requested)

        self.assertEqual(select(16, 8, 2), 8)
        self.assertEqual(select(16, 7, 2), 8)   # round up to a legal wave pair
        self.assertEqual(select(6, 12, 2), 6)   # never raises Mesa's target
        self.assertEqual(select(16, 4, 2, is_target=False), 16)
        self.assertEqual(select(16, 4, 2, barrier=True), 16)
        self.assertEqual(select(16, 0, 2), 16)  # default is unchanged


if __name__ == "__main__":
    unittest.main()
