#!/usr/bin/env python3
"""Add an opt-in Gen8 IR3 dependency-window experiment for A840v2 only.

The A8xx helpers propose 1/4-cycle ALU dependency windows, but these values
are not validated on the user's A840v2. Preserve the known 3/6-cycle defaults
unless IR3_A840V2_EXPERIMENTAL_DELAYS=1 is explicitly supplied at runtime.
Run from the Mesa source root after the Banners A8xx patch stack.
"""

from pathlib import Path
import re


COMPILER = Path("src/freedreno/ir3/ir3_compiler.c")
HEADER = Path("src/freedreno/ir3/ir3_compiler.h")


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one anchor, found {count}")
    return source.replace(old, new, 1)


def main() -> None:
    if not COMPILER.is_file() or not HEADER.is_file():
        raise SystemExit("Run this script from the Mesa source root")

    compiler = COMPILER.read_text()
    header = HEADER.read_text()

    # Refuse to alter the compiler if the A8xx helper contract has changed.
    if not re.search(
        r"ir3_get_alu_to_alu_delay\([^)]*\)\s*\{\s*"
        r"if \(compiler->gen >= 8\)\s*return 1;", header
    ):
        raise SystemExit("Gen8 ALU delay helper missing or changed; refusing to patch")
    if not re.search(
        r"ir3_get_non_alu_delay\([^)]*\)\s*\{\s*"
        r"if \(compiler->gen >= 8\)\s*return 4;", header
    ):
        raise SystemExit("Gen8 non-ALU delay helper missing or changed; refusing to patch")

    # The source patch's profile table used a different legacy 840 ID.  The
    # real KGSL DEVICE_INFO ID on the target A840v2 is 0x44050a31.
    if "case 0x44050A31: /* Adreno 840v2 (KGSL) */" not in compiler:
        compiler = replace_once(
            compiler,
            "    case 0x43050A32: /* Adreno 840 */\n"
            "        return (struct ir3_gpu_profile){70, 20, 16, true};\n",
            "    case 0x43050A32: /* Adreno 840 (legacy ID) */\n"
            "    case 0x44050A31: /* Adreno 840v2 (KGSL) */\n"
            "        return (struct ir3_gpu_profile){70, 20, 16, true};\n",
            "A840v2 compiler profile ID",
        )

    marker = "/* APEX_A840V2_IR3_DEPENDENCY_WINDOWS */"
    if marker in compiler:
        # Upgrade an earlier draft of this experiment, which enabled the
        # candidate timings by default, to the safe opt-in policy.
        compiler = compiler.replace(
            "    * Use the Gen8 dependency windows for A840v2 only. The Gen8\n"
            "    * helpers return 1 cycle for ALU->ALU and 4 for ALU->non-ALU,\n"
            "    * versus the conservative 3/6-cycle defaults above. Keep an\n"
            "    * immediate runtime rollback for device-side A/B validation.\n",
            "    * Experimental: the Gen8 helpers propose 1/4-cycle windows, but\n"
            "    * these values are not validated on A840v2 hardware. Keep the\n"
            "    * established 3/6-cycle defaults unless explicitly enabled\n"
            "    * for an A/B test.\n",
        )
        compiler = compiler.replace(
            '!debug_get_bool_option("IR3_A840V2_LEGACY_DELAYS", false)',
            'debug_get_bool_option("IR3_A840V2_EXPERIMENTAL_DELAYS", false)',
        )

    if marker not in compiler:
        compiler = replace_once(
            compiler,
            "static inline bool\n"
            "ir3_is_a810(const struct fd_dev_id *dev_id)\n"
            "{\n"
            "   return dev_id->chip_id == 0x44010000;\n"
            "}\n",
            "static inline bool\n"
            "ir3_is_a810(const struct fd_dev_id *dev_id)\n"
            "{\n"
            "   return dev_id->chip_id == 0x44010000;\n"
            "}\n\n"
            "static inline bool\n"
            "ir3_is_a840v2(const struct fd_dev_id *dev_id)\n"
            "{\n"
            "   return (dev_id->chip_id & UINT64_C(0xffffffff)) == UINT64_C(0x44050a31);\n"
            "}\n",
            "A840v2 device matcher",
        )

        compiler = replace_once(
            compiler,
            "   compiler->delay_slots.alu_to_alu = 3;\n"
            "   compiler->delay_slots.non_alu = 6;\n"
            "   compiler->delay_slots.cat3_src2_read = 2;\n",
            "   compiler->delay_slots.alu_to_alu = 3;\n"
            "   compiler->delay_slots.non_alu = 6;\n"
            "   compiler->delay_slots.cat3_src2_read = 2;\n\n"
            "   /* APEX_A840V2_IR3_DEPENDENCY_WINDOWS */\n"
            "   /*\n"
            "    * Experimental: the Gen8 helpers propose 1/4-cycle windows, but\n"
            "    * these values are not validated on A840v2 hardware. Keep the\n"
            "    * established 3/6-cycle defaults unless explicitly enabled\n"
            "    * for an A/B test.\n"
            "    */\n"
            "   if (compiler->gen >= 8 && ir3_is_a840v2(dev_id) &&\n"
            "       debug_get_bool_option(\"IR3_A840V2_EXPERIMENTAL_DELAYS\", false)) {\n"
            "      compiler->delay_slots.alu_to_alu = ir3_get_alu_to_alu_delay(compiler);\n"
            "      compiler->delay_slots.non_alu = ir3_get_non_alu_delay(compiler);\n"
            "   }\n",
            "A840v2 IR3 delay policy",
        )

    compiler = compiler.replace("\r\n", "\n")
    if compiler.count("case 0x44050A31: /* Adreno 840v2 (KGSL) */") != 1:
        raise SystemExit("A840v2 profile ID check failed")
    if compiler.count(marker) != 1:
        raise SystemExit("A840v2 delay-policy check failed")
    if 'IR3_A840V2_LEGACY_DELAYS' in compiler:
        raise SystemExit("legacy default-on delay policy remains; refusing to write")
    if 'debug_get_bool_option("IR3_A840V2_EXPERIMENTAL_DELAYS", false)' not in compiler:
        raise SystemExit("A840v2 experiment is not opt-in; refusing to write")

    COMPILER.write_text(compiler)
    print("a840v2_ir3_delays.py: A840v2 profile ID and Gen8 delay policy applied")


if __name__ == "__main__":
    main()
