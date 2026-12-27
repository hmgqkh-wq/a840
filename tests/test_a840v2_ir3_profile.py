#!/usr/bin/env python3
"""Tests for the unconditional A840v2 IR3 hardware-ID registration."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PATCHER = ROOT / "patches/apex/a840v2_ir3_profile.py"
SOURCE = r'''struct ir3_gpu_profile
ir3_get_gpu_profile(uint32_t chip_id)
{
    switch (chip_id) {
    case 0x43050A32: /* Adreno 840 */
        return (struct ir3_gpu_profile){70, 20, 16, true};
    default:
        return (struct ir3_gpu_profile){85, 8, 8, false};
    }
}
'''


class A840v2IR3ProfileTests(unittest.TestCase):
    def run_patcher(self, cwd: Path) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(PATCHER)], cwd=cwd, text=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
        )

    def test_registers_kgsl_chip_id_without_changing_legacy_profile(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            target = root / "src/freedreno/ir3/ir3_compiler.c"
            target.parent.mkdir(parents=True)
            target.write_text(SOURCE)
            result = self.run_patcher(root)
            self.assertEqual(result.returncode, 0, result.stderr)
            patched = target.read_text()
            self.assertIn("case 0x43050A32: /* Adreno 840 (legacy ID) */", patched)
            self.assertIn("case 0x44050A31: /* Adreno 840v2 (KGSL) */", patched)
            self.assertEqual(patched.count("return (struct ir3_gpu_profile){70, 20, 16, true};"), 1)

    def test_is_idempotent(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            target = root / "src/freedreno/ir3/ir3_compiler.c"
            target.parent.mkdir(parents=True)
            target.write_text(SOURCE)
            self.assertEqual(self.run_patcher(root).returncode, 0)
            once = target.read_text()
            second = self.run_patcher(root)
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertEqual(target.read_text(), once)

    def test_refuses_unrecognized_source_anchor(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            target = root / "src/freedreno/ir3/ir3_compiler.c"
            target.parent.mkdir(parents=True)
            target.write_text("/* changed upstream implementation */\n")
            result = self.run_patcher(root)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Refusing to guess", result.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
