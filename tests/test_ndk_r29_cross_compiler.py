from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]

class NDKR29CrossCompilerTests(unittest.TestCase):
    def test_android_build_uses_ndk_r29_clang_and_target(self):
        for name in ("build_turnip.sh", "build_turnip_perf.sh"):
            text = (ROOT / name).read_text()
            self.assertIn("$ndk/clang'", text, name)
            self.assertIn("$ndk/clang++'", text, name)
            self.assertIn("--target=aarch64-linux-android$sdkver", text, name)
            self.assertNotIn("aarch64-linux-android$sdkver-clang", text, name)
            self.assertIn("command -v ccache", text, name)

    def test_debug_symbols_add_g_to_target_compiler(self):
        text = (ROOT / "build_turnip.sh").read_text()
        self.assertIn("--target=aarch64-linux-android$sdkver', '-g'", text)

    def test_a840_workflow_installs_ccache_and_uses_a8xx_stack(self):
        text = (ROOT / ".github/workflows/build-a840v2.yml").read_text()
        self.assertIn("ccache", text)
        self.assertIn('EXTRA_PATCH="patches/a8xx_gen8.patch"', text)
        self.assertIn("patches/a840v2_profile.py", text)
        self.assertIn("SKIP_SOURCE_DOWNLOAD=1", text)

if __name__ == "__main__":
    unittest.main()
