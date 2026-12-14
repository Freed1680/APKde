# AGENTS.md — อ่านก่อนเริ่มงาน

ตรวจเมื่อ 2026-12-14 ที่ head `67bd028` (ถ้า head เปลี่ยนแล้ว ให้เช็กซ้ำ)

## ประหยัดเวลาและโควตา
- `rea-main/` มี 4262 จาก 4356 ไฟล์ แต่ workflow Analyze Single ลบทิ้งแล้ว clone tag `rea-agents-6.9.0` ใหม่ทุกครั้ง การแก้ไฟล์ในนั้นจึงไม่มีผลกับผลรัน (`package-lock.json` ยังใช้เป็น cache key)
- ค้นโค้ดให้จำกัด glob: `analyzer/**,scripts/**,.github/**`
- อ่าน AnalysisReport ตามลำดับ: `summary.md` → `analysis.json` → `build-status.json` → `logs/*.exit`, `rea/*.exit`
- อย่าเปิด `rea/rea-tools.json` ทั้งไฟล์ (11.2 MB จากรายงาน 12.4 MB)

## ระวังอ่านผลผิด (run #7, launcher.apk)
- `jni_methods: 0` นับเฉพาะ lib ที่ใส่ใน `native_lib` (`libgtavs.so` 4.7 KB, dynamic export 1 ตัว) ไม่ใช่ทั้ง APK
- JNI exports อยู่ที่ `libnsm161.so`, `libnsmem.so` (ตัวละ 16) และ `libs61.so`, `libshv.so` (ตัวละ 9) ดู `native/NATIVE-ELF-ANALYSIS.md`
- REA `.exit = 0` แปลว่าเรียกเครื่องมือไม่ error เท่านั้น ผล JNI bindings คือ 34 รายการ: matched 0, ambiguous 16, unknown 18

## ส่วนของ HANDOFF.txt ที่ล้าสมัย
- เขียนว่า Tests failure: ที่ `67bd028` Tests #83 ผ่านแล้ว
- เขียนว่าพัฒนาบน feature branch: รวมเข้า `main` แล้ว (`e7c5799`)
- run #7 สำเร็จและ `build_succeeded: true` แต่ยังไม่พบบันทึกว่าติดตั้งทดสอบ APK บนเครื่อง

## ข้อเสนอ (ยังไม่ได้ทำ รอเจ้าของ repo สั่ง)
1. `scripts/rea_android_batch.mjs`: เก็บใน `rea-tools.json` แค่ชื่อ tool ตอนนี้ไฟล์ใหญ่นี้ถูกคัดลอกเข้า ModifiedProject ด้วย
2. `analyzer/apkanalyzer/single.py`: สรุป JNI exports ของทุก lib ใน `summary.md`
3. เลิก vendor `rea-main/` (ต้องย้าย cache key ก่อน)
