#!/usr/bin/env python3
"""Opt in to a 64 KiB compute shared-memory limit on the three-slice A840v2 only.

The upstream/Banners-wide 32 -> 64 KiB edit can affect unrelated A8xx GPUs.
This patch is deliberately device-scoped and is not included in the default build.
Run from the Mesa source root after patches/a8xx_gen8.patch.
"""
from __future__ import annotations

import ast
from pathlib import Path
import re
import sys

TARGET = Path("src/freedreno/common/freedreno_devices.py")
CHIP_ID = 0xFFFF44050A31


def _name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = _name(node.value)
        return f"{parent}.{node.attr}" if parent else node.attr
    return None


def _target_add_gpus(tree: ast.AST) -> ast.Call:
    found: list[ast.Call] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or _name(node.func) != "add_gpus" or not node.args:
            continue
        ids = node.args[0]
        if not isinstance(ids, (ast.List, ast.Tuple)):
            continue
        for item in ids.elts:
            if not isinstance(item, ast.Call) or _name(item.func) != "GPUId":
                continue
            for kw in item.keywords:
                if kw.arg == "chip_id":
                    try:
                        if ast.literal_eval(kw.value) == CHIP_ID:
                            found.append(node)
                    except (ValueError, TypeError):
                        pass
    if len(found) != 1:
        raise SystemExit(f"A840v2 64 KiB opt-in: expected one 3-slice device entry, found {len(found)}")
    text = ast.unparse(found[0])
    if "num_slices=3" not in text or "gmem_size=18 * 1024 * 1024" not in text:
        raise SystemExit("A840v2 64 KiB opt-in: target chip ID no longer matches the known 3-slice profile")
    return found[0]


def main() -> None:
    if not TARGET.is_file():
        raise SystemExit(f"{TARGET}: run this script from the Mesa source root")

    source = TARGET.read_text()
    tree = ast.parse(source, filename=str(TARGET))
    call = _target_add_gpus(tree)
    lines = source.splitlines(keepends=True)
    start = call.lineno - 1
    end = call.end_lineno
    block = "".join(lines[start:end])

    new = "cs_shared_mem_size = 64 * 1024"
    if re.search(r"cs_shared_mem_size\s*=\s*64\s*\*\s*1024", block):
        print("A840v2 shared memory: 64 KiB already enabled (A840v2 only)")
        return
    block, count = re.subn(
        r"cs_shared_mem_size\s*=\s*32\s*\*\s*1024",
        new,
        block,
        count=1,
    )
    if count != 1:
        raise SystemExit(
            "A840v2 shared memory: expected exactly one 32 KiB setting in the target entry; "
            "refusing to alter shared A8xx defaults"
        )
    updated = "".join(lines[:start]) + block + "".join(lines[end:])
    ast.parse(updated, filename=str(TARGET))
    TARGET.write_text(updated)
    print("A840v2 shared memory: enabled 64 KiB for chip_id 0xffff44050A31 only")


if __name__ == "__main__":
    main()
