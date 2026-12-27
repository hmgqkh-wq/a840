# Turnip APEX — Adreno A840v2 first-stage patch

## Applied change

Base: Banners A8xx recipe, Mesa `main` resolved by the combined workflow. The supplied Banners snapshot records Mesa commit `6bdce2d3e53f35b3bed209688bffe83c0757b272`.

The dedicated `.github/workflows/build-a840v2.yml` applies `patches/apex/a840_profiled_autotune.py` after the A8xx patch stack. The script changes only `src/freedreno/vulkan/tu_autotune.cc`.

For chip ID `0x44050a31` (the three-slice A840 entry), and only when neither `TU_AUTOTUNE_ALGO` nor the Mesa `drirc` override is set, the driver selects Turnip's existing `PROFILED` GMEM/SYSMEM autotuner instead of the generic `BANDWIDTH` estimator. This samples GPU timestamp durations for render passes and updates the GMEM/SYSMEM choice distribution over time. Other GPU IDs and explicit overrides are unchanged.

This is a targeted policy experiment, not a measured FPS claim. Mesa documents `profiled` as generally more accurate than bandwidth estimation, while warning that its probabilistic sampling can increase FPS variance. A real A840v2 A/B run is required before calling it a performance win.

The original unified diff is in `patches/apex/0001-a840v2-profiled-gmem-sysmem-autotune.patch`.

## Shared-memory setting — conservative by default, A840v2-only experiment

The general Banners `a8xx_shared_mem.py` changes `cs_shared_mem_size` from 32 KiB to 64 KiB across every A8xx device entry. The dedicated A840v2 workflow deliberately does **not** run that global patch. Its default remains Mesa's 32 KiB value.

An optional experiment, `patches/apex/a840v2_shared_mem_64k.py`, changes the value to 64 KiB only inside the exact `0xffff44050A31` A840v2 entry, after verifying the 18 MiB / six-CCU / three-slice profile. Other A8xx entries are not modified. The workflow input `a840v2_64k_shared_memory` defaults to `false`; leave it disabled for the first build. Enable it only for a separate device-side compute correctness and A/B test. The source-level guard proves the patch is narrowly scoped; it does not prove that 64 KiB is physically safe or faster on the phone.

## Override / rollback

Set `TU_AUTOTUNE_ALGO=bandwidth` in the app/container environment to restore the previous policy for an A/B run. `TU_AUTOTUNE_ALGO=profiled` explicitly selects the same measured path. Other existing supported values remain available (`profiled_imm`, `prefer_sysmem`, `prefer_gmem`).

To fully roll back, remove `patches/apex/a840_profiled_autotune.py` from the A8xx `extra_script` value in `.github/workflows/turnip_build_combined.yml` and rebuild.

## Validation performed

- Banners' A8xx common patch series applied to the supplied Mesa snapshot.
- `a8xx_gen8.patch` applied with the build pipeline's configured fuzz level, with no rejected hunks.
- The A8xx Python preparation scripts completed; the resulting `freedreno_devices.py` passed Python syntax compilation.
- The APEX script applied once and was idempotent on a second invocation.
- Chip-ID matching was checked against the A840, A830, and A850 IDs; the condition is restricted to low 32-bit ID `0x44050a31`.
- The final C++ source was not compiled here: this environment does not contain the Android NDK / the Banners Android build toolchain. It still requires a CI or local Android build and real-device validation.

## Device-specific observations

The Mesa device matcher already recognizes the supplied A840 ID using its `0xffff` wildcard fuse-ID comparison, so a separate GPU-ID registration patch is not needed. The three-slice A840 entry remains `18 MiB GMEM`, `6 CCU`, `3 slices`, `96x32` tile alignment. Banners' existing shared-memory policy is retained as-is pending a real hardware test.

## A840v2 IR3 dependency-window experiment

The Banners Gen8 patch defines candidate shorter dependency windows (1 cycle
for ALU→ALU and 4 cycles for ALU→non-ALU), but they are not validated on the
A840v2 hardware. The build always registers the KGSL chip ID `0x44050a31` in the IR3 hardware
profile table. The separate optional delay patch adds an A840v2-only runtime gate; the established 3/6-cycle defaults remain active normally.

For controlled A/B testing only, set
`IR3_A840V2_EXPERIMENTAL_DELAYS=1` in the app/container environment. Unset the
variable to return to the conservative defaults. Test graphics and compute
correctness before comparing frame times; do not treat the candidate values
as a guaranteed performance improvement.

## Dedicated GitHub build workflow

Use `.github/workflows/build-a840v2.yml` for this device-specific build. It checks the three-slice A840v2 source profile, applies the A8xx patch stack in strict mode, runs the patch-safety tests, builds the Android `arm64-v8a` KGSL driver, validates the resulting ZIP and checks that `libvulkan_freedreno.so` is an AArch64 ELF before uploading the artifact.

Recommended first run: leave `mesa_commit` empty (current Mesa `main`), keep `profiled_autotune=true`, keep `include_ir3_experiment=true` (the runtime timing experiment remains disabled unless explicitly enabled in the game/container environment), and leave `a840v2_64k_shared_memory=false` (conservative 32 KiB).

The job records the exact Mesa commit in `A840v2-build-summary.txt`. Reuse that full commit in later runs when you need reproducible A/B comparisons. A successful CI compile is not a substitute for testing the driver on the A840v2 phone.

## Validation performed for this package

- 21 Python regression tests passed.
- The full common A8xx patch sequence and `a8xx_gen8.patch` applied to a clean Mesa source snapshot, followed by all default A840v2 preparation scripts.
- The source verifier accepted the exact A840v2 profile: 18 MiB GMEM, six CCUs, three slices, and the conservative 32 KiB shared-memory setting.
- The optional 64 KiB patch was separately applied and verified to change only the A840v2 device entry.
- The resulting Python device table passed syntax compilation.
- This environment did not run the Android NDK build and did not run graphics or compute tests on the physical phone. No FPS or stability improvement is claimed yet.


## A840v2-only IR3 register-allocation experiment

The next compiler experiment is in `patches/apex/a840v2_ra_tuning.py`. Mesa's
normal register allocator already derives an occupancy target from the actual
shader pressure and device register-file properties. The APEX change does not
replace that calculation. It adds an opt-in override that can **lower** the
chosen target wave count, allowing a shader to use a larger register budget
before spilling. This can help only in workloads where reduced spilling is
worth more than the lost occupancy; it can also make performance worse.

The override is ignored for every other GPU and for compute shaders that use a
control barrier, where all workgroup waves must remain concurrently resident.
The wave count is rounded up to A840v2's wave granularity and is never raised
above Mesa's original target. The default (`IR3_A840V2_RA_TARGET_WAVES=0`, or
unset) is byte-for-byte the original automatic policy in this decision path.

For A/B diagnostics on A840v2 only:

- `IR3_A840V2_RA_STATS=1` logs shader stage, pre-allocation pressure, initial
  and selected wave targets, and the resulting register-pressure budget.
- `IR3_A840V2_RA_TARGET_WAVES=16`, `8`, `4`, or `2` asks the allocator to try
  those upper targets, subject to the safety rules above. Start with the
  default run, then change one value at a time and compare identical scenes.

Both environment settings use Mesa's `DEBUG_GET_ONCE_*` accessors, so values
are read once per driver process. Fully close and relaunch the game/container
after changing them; changing a variable in an already-running process will
not reconfigure the allocator.

This is a measurement hook, not a preselected winning setting. No override is
enabled by the build workflow, and no FPS gain is claimed until repeated
frame-time measurements and shader correctness tests on the A840v2 establish
one. The normal rollback is simply to unset both variables.
