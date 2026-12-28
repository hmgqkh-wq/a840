# فرم ثبت نتیجهٔ آزمون دستگاه — Adreno 840

دستگاه: OnePlus 15 / CPH2745 / Adreno 840  
برنامه: Peanuts Native 0.2.3 و GameHub  
بازی: Ori and the Will of the Wisps  
Mesa commit: `6bdce2d3e53f35b3bed209688bffe83c0757b272`

| نسخه | Peanuts اجرا شد؟ | ۱۰ دقیقه پایدار؟ | Device Lost / Crash | FPS میانگین GameHub | 1% Low | دمای شروع/پایان | یادداشت |
|---|---|---|---|---:|---:|---|---|
| full | | | | | | | |
| no-shuffle | | | | | | | |
| no-subgroup | | | | | | | |
| no-vbo-alias | | | | | | | |
| base-no-gen8 | | | | | | | |

## کنترل prewarm روی نسخهٔ فعلی

| حالت | Background pipelines | GPL | Ori اجرا شد؟ | Device Lost / Crash | یادداشت |
|---|---|---|---|---|---|
| A | ON | ON | | | اجرای فعلی گزارش‌شده |
| B | OFF | ON | | | فقط prewarm تغییر کند |
| C | OFF | OFF | | | فقط پس از ثبت B؛ GPL هم خاموش شود |

## شرایط ثابت

رزولوشن:  
محدودکنندهٔ FPS:  
Frame Generation / Scaling:  
صحنه یا Save دقیق:  
حالت cache: سرد / گرم  
مدت تست:  

**قاعده:** در هر مقایسه فقط یک متغیر را تغییر بده؛ نتیجهٔ تست سرد را با تست گرم مخلوط نکن.
