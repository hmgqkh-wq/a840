#!/usr/bin/env python3
"""Regression tests for the A840v2-only IR3 delay experiment patcher."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "patches/apex/a840v2_ir3_delays.py"
HEADER = r"""
static inline unsigned
ir3_get_alu_to_alu_delay(struct ir3_compiler *compiler)
{
   if (compiler->gen >= 8)
      return 1;
   if (compiler->gen >= 7)
      return 2;
   return 3;
}
static inline unsigned
ir3_get_non_alu_delay(struct ir3_compiler *compiler)
{
   if (compiler->gen >= 8)
      return 4;
   if (compiler->gen >= 7)
      return 5;
   return 6;
}
"""

BASE = r"""
struct ir3_gpu_profile
ir3_get_gpu_profile(uint32_t chip_id)
{
   switch (chip_id) {
    case 0x43050A32: /* Adreno 840 */
        return (struct ir3_gpu_profile){70, 20, 16, true};
   }
}

static inline bool
ir3_is_a810(const struct fd_dev_id *dev_id)
{
   return dev_id->chip_id == 0x44010000;
}

void
ir3_compiler_create(void)
{
   compiler->delay_slots.alu_to_alu = 3;
   compiler->delay_slots.non_alu = 6;
   compiler->delay_slots.cat3_src2_read = 2;
   if (compiler->gen >= 6) {
      do_other_thing();
   }
}
"""


class A840v2IR3PatchTests(unittest.TestCase):
    def run_patcher(self, root: Path) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(SCRIPT)],
            cwd=root,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )

    def source_tree(self, root: Path, compiler: str = BASE, header: str = HEADER) -> Path:
        ir3 = root / "src/freedreno/ir3"
        ir3.mkdir(parents=True)
        (ir3 / "ir3_compiler.c").write_text(compiler)
        (ir3 / "ir3_compiler.h").write_text(header)
        return ir3 / "ir3_compiler.c"

    def test_fresh_patch_is_a840v2_scoped_and_opt_in(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            compiler_path = self.source_tree(root)
            result = self.run_patcher(root)
            self.assertEqual(result.returncode, 0, result.stderr)
            source = compiler_path.read_text()
            self.assertIn("case 0x44050A31: /* Adreno 840v2 (KGSL) */", source)
            self.assertIn("(dev_id->chip_id & UINT64_C(0xffffffff)) == UINT64_C(0x44050a31)", source)
            self.assertIn('debug_get_bool_option("IR3_A840V2_EXPERIMENTAL_DELAYS", false)', source)
            self.assertNotIn("IR3_A840V2_LEGACY_DELAYS", source)
            self.assertIn("compiler->delay_slots.alu_to_alu = 3;", source)
            self.assertIn("compiler->delay_slots.non_alu = 6;", source)
            self.assertEqual(source.count("APEX_A840V2_IR3_DEPENDENCY_WINDOWS"), 1)

    def test_chip_matcher_only_accepts_the_supplied_a840v2_id(self):
        def is_a840v2(chip_id: int) -> bool:
            return (chip_id & 0xFFFFFFFF) == 0x44050A31

        self.assertTrue(is_a840v2(0xFFFF44050A31))
        self.assertTrue(is_a840v2(0x44050A31))
        self.assertFalse(is_a840v2(0x44050001))  # A830
        self.assertFalse(is_a840v2(0x44051431))  # A850
        self.assertFalse(is_a840v2(0x44050A21))  # two-slice A840

    def test_patch_is_idempotent(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            compiler_path = self.source_tree(root)
            first = self.run_patcher(root)
            self.assertEqual(first.returncode, 0, first.stderr)
            once = compiler_path.read_text()
            second = self.run_patcher(root)
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertEqual(compiler_path.read_text(), once)

    def test_upgrades_prior_default_on_experiment_to_opt_in(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            legacy = BASE.replace(
                "case 0x43050A32: /* Adreno 840 */",
                "case 0x43050A32: /* Adreno 840 (legacy ID) */\n"
                "    case 0x44050A31: /* Adreno 840v2 (KGSL) */",
            ).replace(
                "static inline bool\nir3_is_a810",
                "static inline bool\nir3_is_a840v2(const struct fd_dev_id *dev_id)\n"
                "{\n   return (dev_id->chip_id & UINT64_C(0xffffffff)) == UINT64_C(0x44050a31);\n}\n\n"
                "static inline bool\nir3_is_a810",
            ).replace(
                "   compiler->delay_slots.cat3_src2_read = 2;",
                "   compiler->delay_slots.cat3_src2_read = 2;\n\n"
                "   /* APEX_A840V2_IR3_DEPENDENCY_WINDOWS */\n"
                "   /*\n"
                "    * Use the Gen8 dependency windows for A840v2 only. The Gen8\n"
                "    * helpers return 1 cycle for ALU->ALU and 4 for ALU->non-ALU,\n"
                "    * versus the conservative 3/6-cycle defaults above. Keep an\n"
                "    * immediate runtime rollback for device-side A/B validation.\n"
                "    */\n"
                "   if (compiler->gen >= 8 && ir3_is_a840v2(dev_id) &&\n"
                "       !debug_get_bool_option(\"IR3_A840V2_LEGACY_DELAYS\", false)) {\n"
                "      compiler->delay_slots.alu_to_alu = ir3_get_alu_to_alu_delay(compiler);\n"
                "      compiler->delay_slots.non_alu = ir3_get_non_alu_delay(compiler);\n"
                "   }",
            )
            compiler_path = self.source_tree(root, legacy)
            result = self.run_patcher(root)
            self.assertEqual(result.returncode, 0, result.stderr)
            source = compiler_path.read_text()
            self.assertNotIn("IR3_A840V2_LEGACY_DELAYS", source)
            self.assertIn('debug_get_bool_option("IR3_A840V2_EXPERIMENTAL_DELAYS", false)', source)

    def test_refuses_unrecognized_gen8_helper_values(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            compiler_path = self.source_tree(root, header=HEADER.replace("return 1;", "return 2;", 1))
            before = compiler_path.read_text()
            result = self.run_patcher(root)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(compiler_path.read_text(), before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
