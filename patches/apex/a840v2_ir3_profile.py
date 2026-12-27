#!/usr/bin/env python3
"""Register the KGSL-reported A840v2 chip ID in the IR3 GPU profile table.

This hardware identity is always installed for the A840v2 build. Experimental
scheduler/dependency-window changes remain in the separate opt-in patcher.
Run from the Mesa source root after the A8xx Gen8 patch stack.
"""
from pathlib import Path

TARGET = Path("src/freedreno/ir3/ir3_compiler.c")
PROFILE_CASE = "case 0x44050A31: /* Adreno 840v2 (KGSL) */"
OLD = (
    "    case 0x43050A32: /* Adreno 840 */\n"
    "        return (struct ir3_gpu_profile){70, 20, 16, true};\n"
)
NEW = (
    "    case 0x43050A32: /* Adreno 840 (legacy ID) */\n"
    "    case 0x44050A31: /* Adreno 840v2 (KGSL) */\n"
    "        return (struct ir3_gpu_profile){70, 20, 16, true};\n"
)


def main() -> None:
    if not TARGET.is_file():
        raise SystemExit(f"{TARGET}: run this script from the Mesa source root")
    source = TARGET.read_text()
    if PROFILE_CASE in source:
        print("A840v2 IR3 hardware profile: already present")
        return
    if source.count(OLD) != 1:
        raise SystemExit(
            "A840v2 IR3 hardware profile: expected one legacy Adreno 840 profile anchor; "
            f"found {source.count(OLD)}. Refusing to guess."
        )
    updated = source.replace(OLD, NEW, 1)
    if updated.count(PROFILE_CASE) != 1:
        raise SystemExit("A840v2 IR3 hardware profile: post-edit verification failed")
    TARGET.write_text(updated)
    print("A840v2 IR3 hardware profile: registered KGSL ID 0x44050a31")


if __name__ == "__main__":
    main()
