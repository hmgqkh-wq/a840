#!/usr/bin/env python3
"""Build-safety regression tests for A840v2 patching and profile verification."""
from pathlib import Path
import os
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
AUTOTUNE_PATCHER = ROOT / "patches/apex/a840_profiled_autotune.py"
PROFILE_VERIFIER = ROOT / "patches/apex/verify_a840v2_source.py"
SHARED_MEM_PATCHER = ROOT / "patches/apex/a840v2_shared_mem_64k.py"

AUTOTUNE_BASE = r"""
void sample()
{
      if (!algo_strv.empty()) {
         algo = algorithm::BANDWIDTH;
      }
}
"""

PROFILE_SOURCE = r"""
add_gpus([
    GPUId(chip_id=0xffff44050A31, name="Adreno (TM) 840"),
], A6xxGPUInfo(
    CHIP.A8XX,
    [a7xx_base, a7xx_gen3, a8xx_base, a8xx_gen2, a8xx_vpc_cache_lg],
    gmem_size=18 * 1024 * 1024,
    num_ccu=6,
    num_slices=3,
    wave_granularity=2,
    cs_shared_mem_size=32 * 1024,
))
"""


def write_verifier_sources(root: Path) -> None:
    compiler = root / "src/freedreno/ir3/ir3_compiler.c"
    compiler.parent.mkdir(parents=True, exist_ok=True)
    compiler.write_text(
        'case 0x44050A31: /* Adreno 840v2 (KGSL) */\n'
        '        return (struct ir3_gpu_profile){70, 20, 16, true};\n'
        'debug_get_bool_option("IR3_A840V2_EXPERIMENTAL_DELAYS", false);\n'
    )
    ra = root / "src/freedreno/ir3/ir3_ra.c"
    ra.write_text(
        'APEX_A840V2_RA_OCCUPANCY_TUNING\n'
        'DEBUG_GET_ONCE_NUM_OPTION(a840v2_ra_target_waves, "IR3_A840V2_RA_TARGET_WAVES", 0);\n'
        'DEBUG_GET_ONCE_BOOL_OPTION(a840v2_ra_stats, "IR3_A840V2_RA_STATS", false);\n'
        'v->shader->nir->info.uses_control_barrier\n'
    )
    autotune = root / "src/freedreno/vulkan/tu_autotune.cc"
    autotune.parent.mkdir(parents=True, exist_ok=True)
    autotune.write_text("APEX_A840V2_PROFILED_AUTOTUNE\n")


class A840v2BuildSafetyTests(unittest.TestCase):
    def run_script(self, script: Path, cwd: Path, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
        child_env = os.environ.copy()
        if env:
            child_env.update(env)
        return subprocess.run(
            [sys.executable, str(script)], cwd=cwd, env=child_env, text=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
        )

    def test_profiled_autotune_patcher_is_scoped_idempotent_and_override_safe(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            target = root / "src/freedreno/vulkan/tu_autotune.cc"
            target.parent.mkdir(parents=True)
            target.write_text(AUTOTUNE_BASE)
            first = self.run_script(AUTOTUNE_PATCHER, root)
            self.assertEqual(first.returncode, 0, first.stderr)
            once = target.read_text()
            self.assertIn("APEX_A840V2_PROFILED_AUTOTUNE", once)
            self.assertIn("algo_strv.empty()", once)
            self.assertIn("0x44050a31ull", once)
            self.assertIn("algo = algorithm::PROFILED;", once)
            second = self.run_script(AUTOTUNE_PATCHER, root)
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertEqual(target.read_text(), once)

    def test_profiled_autotune_patcher_fails_closed_on_source_drift(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            target = root / "src/freedreno/vulkan/tu_autotune.cc"
            target.parent.mkdir(parents=True)
            target.write_text("void sample() {}\n")
            before = target.read_text()
            result = self.run_script(AUTOTUNE_PATCHER, root)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(target.read_text(), before)

    def test_a840v2_device_profile_verifier_accepts_correct_profile(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            target = root / "src/freedreno/common/freedreno_devices.py"
            target.parent.mkdir(parents=True)
            target.write_text(PROFILE_SOURCE)
            write_verifier_sources(root)
            result = self.run_script(PROFILE_VERIFIER, root)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('"slice_count": 3', result.stdout)


    def test_64k_shared_memory_patch_changes_a840v2_only_and_is_idempotent(self):
        source = PROFILE_SOURCE + r"""
add_gpus([GPUId(chip_id=0xffff44050A21, name="Adreno 840 2-slice")], A6xxGPUInfo(
    CHIP.A8XX, [a8xx_gen2], gmem_size=12 * 1024 * 1024,
    num_ccu=4, num_slices=2, cs_shared_mem_size=32 * 1024,
))
add_gpus([GPUId(chip_id=0xffff44050001, name="Adreno 830")], A6xxGPUInfo(
    CHIP.A8XX, [a8xx_gen2], gmem_size=12 * 1024 * 1024,
    num_ccu=4, num_slices=2, cs_shared_mem_size=32 * 1024,
))
"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            target = root / "src/freedreno/common/freedreno_devices.py"
            target.parent.mkdir(parents=True)
            target.write_text(source)
            write_verifier_sources(root)
            first = self.run_script(SHARED_MEM_PATCHER, root)
            self.assertEqual(first.returncode, 0, first.stderr)
            changed = target.read_text()
            self.assertEqual(len(re.findall(r"cs_shared_mem_size\s*=\s*64\s*\*\s*1024", changed)), 1)
            self.assertEqual(len(re.findall(r"cs_shared_mem_size\s*=\s*32\s*\*\s*1024", changed)), 2)
            second = self.run_script(SHARED_MEM_PATCHER, root)
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertEqual(target.read_text(), changed)
            verify = self.run_script(PROFILE_VERIFIER, root)
            self.assertEqual(verify.returncode, 0, verify.stderr)
            self.assertIn('"compute_shared_memory_kib": 64', verify.stdout)

    def test_github_workflow_is_strict_and_keeps_risky_options_opt_in(self):
        workflow = (ROOT / ".github/workflows/build-a840v2.yml").read_text()
        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn('PATCH_STRICT: "1"', workflow)
        self.assertIn('REQUIRE_A840V2: "1"', workflow)
        self.assertIn("default: false", workflow.split("a840v2_64k_shared_memory:", 1)[1].split("permissions:", 1)[0])
        self.assertNotIn("patches/a8xx_shared_mem.py", workflow)
        self.assertIn('if [[ "$A840V2_64K_SHARED_MEMORY" == "true" ]]', workflow)
        self.assertIn('scripts+=(patches/apex/a840v2_shared_mem_64k.py)', workflow)
        self.assertIn('scripts+=(patches/apex/a840v2_ra_tuning.py)', workflow)
        self.assertIn('patches/apex/a840v2_ir3_profile.py', workflow)
        self.assertIn('scripts+=(patches/apex/a840v2_ir3_profile.py)', workflow)
        self.assertIn('patches/apex/a840v2_ra_tuning.py', workflow)
        self.assertIn("unzip -tq", workflow)
        self.assertIn("readelf -h", workflow)
        self.assertIn("runs-on: ubuntu-24.04", workflow)
        self.assertIn("actions/checkout@v7", workflow)
        self.assertIn("actions/setup-python@v7", workflow)
        self.assertIn("actions/upload-artifact@v7", workflow)
        self.assertNotRegex(workflow, r"actions/(?:checkout|setup-python|upload-artifact)@v[1-5](?:\s|$)")

    def test_profile_verifier_accepts_conservative_32k_shared_memory(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            target = root / "src/freedreno/common/freedreno_devices.py"
            target.parent.mkdir(parents=True)
            target.write_text(PROFILE_SOURCE)
            write_verifier_sources(root)
            result = self.run_script(PROFILE_VERIFIER, root)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('"compute_shared_memory_kib": 32', result.stdout)


    def test_profile_verifier_honors_disabled_optional_experiments(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            target = root / "src/freedreno/common/freedreno_devices.py"
            target.parent.mkdir(parents=True)
            target.write_text(PROFILE_SOURCE)
            write_verifier_sources(root)
            (root / "src/freedreno/ir3/ir3_compiler.c").write_text(
                'case 0x44050A31: /* Adreno 840v2 (KGSL) */\n'
                '        return (struct ir3_gpu_profile){70, 20, 16, true};\n'
            )
            (root / "src/freedreno/vulkan/tu_autotune.cc").write_text("/* baseline autotune */\n")
            result = self.run_script(
                PROFILE_VERIFIER, root,
                env={"PROFILED_AUTOTUNE": "false", "INCLUDE_IR3_EXPERIMENT": "false"},
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('"ir3_a840v2_profile": "verified"', result.stdout)
            self.assertIn('"gmem_sysmem_autotune": "not-requested"', result.stdout)

    def test_a840v2_device_profile_verifier_rejects_wrong_slice_count(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            target = root / "src/freedreno/common/freedreno_devices.py"
            target.parent.mkdir(parents=True)
            target.write_text(PROFILE_SOURCE.replace("num_slices=3", "num_slices=2"))
            write_verifier_sources(root)
            result = self.run_script(PROFILE_VERIFIER, root)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("three slices", result.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
