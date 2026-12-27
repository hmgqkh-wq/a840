# ساخت Turnip برای Adreno 840v2

- سورس Mesa همراه پروژه، snapshot با شناسه ثبت‌شده در `mesa_hash.txt` است.
- بیلد Android با NDK r29 و کامپایلرهای `clang` / `clang++` به‌همراه `--target` انجام می‌شود.
- پشته A8xx و اصلاحات KGSL از `patches/a8xx_gen8.patch` و سری `patches/a8xx-winnative` اعمال می‌شوند.
- پروفایل 3-slice مربوط به شناسه `0xffff44050A31` بررسی می‌شود.
- مقدار shared memory روی 32 KiB باقی می‌ماند؛ تغییر آزمایشی سراسری 64 KiB فعال نیست.
- اجرای بیلد: GitHub → Actions → Build Turnip A840v2 (NDK r29) → Run workflow.

این پروژه تا اجرای موفق GitHub Actions و آزمون روی دستگاه، ادعای موفقیت کامپایل یا افزایش FPS ندارد.
