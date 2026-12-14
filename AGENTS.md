# AGENTS.md — อ่านก่อนเริ่มงาน

ตรวจเมื่อ 2026-12-14 ที่ head `808dae5` (อัปเดตหลัง workflow #8 เริ่มทำงาน)

## ประหยัดเวลาและโควตา
- `rea-main/` มี 4262 จาก 4356 ไฟล์ แต่ workflow Analyze Single ลบทิ้งแล้ว clone tag `rea-agents-6.9.0` ใหม่ทุกครั้ง การแก้ไฟล์ในนั้นจึงไม่มีผลกับผลรัน (`package-lock.json` ยังใช้เป็น cache key)
- ค้นโค้ดให้จำกัด glob: `analyzer/**,scripts/**,.github/**`
- อ่าน AnalysisReport ตามลำดับ: `summary.md` → `analysis.json` → `build-status.json` → `logs/*.exit`, `rea/*.exit`
- อย่าเปิด `rea/rea-tools.json` ทั้งไฟล์ (11.2 MB จากรายงาน 12.4 MB)

## ระวังอ่านผลผิด (run #7, launcher.apk)
- `jni_methods: 0` นับเฉพาะ lib ที่ใส่ใน `native_lib` (`libgtavs.so` 4.7 KB, dynamic export 1 ตัว) ไม่ใช่ทั้ง APK
- JNI exports อยู่ที่ `libnsm161.so`, `libnsmem.so` (ตัวละ 16) และ `libs61.so`, `libshv.so` (ตัวละ 9) ดู `native/NATIVE-ELF-ANALYSIS.md`
- REA `.exit = 0` แปลว่าเรียกเครื่องมือไม่ error เท่านั้น ผล JNI bindings คือ 34 รายการ: matched 0, ambiguous 16, unknown 18

## งานปัจจุบัน: กู้คืน Source Project ให้ครบที่สุด
- Run #8 `Analyze Single APK (REA)` id `49315323581`, branch `main`, head `808dae5`; ตอนตรวจยัง `in_progress` และ connector ตอบ log 404 จึงห้ามสรุปผลหรือเริ่ม run ซ้ำจนกว่าจะตรวจสถานะใหม่
- เมื่อจบ ให้ `list_artifacts` ด้วย run id นี้ แล้วตรวจ `AnalysisReport`, `ModifiedProject`, `JADX-Java-Source` และ APK/XAPK ที่สร้างได้; อย่าถือว่า workflow success อย่างเดียวแปลว่า source ครบ
- ตรวจรายงานตามลำดับ `summary.md` → `analysis.json` → `build-status.json` → `logs/*.exit` และ `rea/*.exit`; จากนั้นตรวจ ZIP inventory และจำนวนไฟล์จริงใน `ModifiedProject/work/<name>`, `java-source/`, `analysis/native/`, `analysis/ghidra/`
- `work/<name>/` คือ FULL Apktool decode ที่แก้ไขและ Build ได้ (smali ทุก classes*.dex, resources, manifest, assets, lib ทุก ABI ตามที่อยู่ใน APK); `java-source/` คือ JADX output ที่สร้างกลับมาเพื่ออ่าน ไม่ใช่ source ต้นฉบับ และอาจไม่ครบแม้ APK decode/build ผ่าน
- Native `.so`: `native_elf_analysis.py` ให้เฉพาะ ELF metadata/symbols/strings ไม่ใช่ C/C++ source; workflow มี Ghidra headless แบบเลือกเปิด (`with_ghidra`, default false) เพื่อสร้าง pseudo-C/disassembly เพิ่ม ไม่ใช่ source ต้นฉบับ
- ถ้า input เป็น XAPK/APKS/APKM: workflow แกะ bundle เพื่อเลือก base และสร้าง analysis view แต่ `assemble_project.py` ระบุชัดว่า editable `work/` มี BASE APK เท่านั้น; splits ต้องตรวจจาก `bundle-info.json` และผล `ModifiedProject.xapk` แยกต่างหาก ห้ามอ้างว่าโปรเจกต์รวมทุก split แล้ว
- เป้าหมายที่ถูกต้องคือเก็บหลักฐาน/ไฟล์ที่กู้คืนได้ครบและทำให้ Build ซ้ำได้ ไม่ใช่รับประกันกู้ source ต้นฉบับ, comments, ชื่อตัวแปร หรือ native C/C++ เดิมกลับมาได้

## ส่วนของ HANDOFF.txt ที่ล้าสมัย
- เขียนว่า Tests failure: ที่ `67bd028` Tests #83 ผ่านแล้ว
- เขียนว่าพัฒนาบน feature branch: รวมเข้า `main` แล้ว (`e7c5799`)
- run #7 สำเร็จและ `build_succeeded: true` แต่ยังไม่พบบันทึกว่าติดตั้งทดสอบ APK บนเครื่อง

## ข้อเสนอ (ยังไม่ได้ทำ รอเจ้าของ repo สั่ง)
1. `scripts/rea_android_batch.mjs`: เก็บใน `rea-tools.json` แค่ชื่อ tool ตอนนี้ไฟล์ใหญ่นี้ถูกคัดลอกเข้า ModifiedProject ด้วย
2. `analyzer/apkanalyzer/single.py`: สรุป JNI exports ของทุก lib ใน `summary.md`
3. เลิก vendor `rea-main/` (ต้องย้าย cache key ก่อน)
