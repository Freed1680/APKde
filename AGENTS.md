# AGENTS.md — อ่านก่อนเริ่มงาน

ตรวจเมื่อ 2026-12-14 ที่ head `a939fe8` (เอกสารอัปเดตหลัง workflow #8 เริ่มทำงาน; run #8 ยังคงอ้างอิง `808dae5`)

## ประหยัดเวลาและโควตา
- `rea-main/` มี 4262 จาก 4356 ไฟล์ แต่ workflow Analyze Single ลบทิ้งแล้ว clone tag `rea-agents-6.9.0` ใหม่ทุกครั้ง การแก้ไฟล์ในนั้นจึงไม่มีผลกับผลรัน (`package-lock.json` ยังใช้เป็น cache key)
- ค้นโค้ดให้จำกัด glob: `analyzer/**,scripts/**,.github/**`
- อ่าน AnalysisReport ตามลำดับ: `summary.md` → `analysis.json` → `build-status.json` → `logs/*.exit`, `rea/*.exit`
- อย่าเปิด `rea/rea-tools.json` ทั้งไฟล์ (11.2 MB จากรายงาน 12.4 MB)

## ระวังอ่านผลผิด (run #7, launcher.apk)
- `jni_methods: 0` นับเฉพาะ lib ที่ใส่ใน `native_lib` (`libgtavs.so` 4.7 KB, dynamic export 1 ตัว) ไม่ใช่ทั้ง APK
- JNI exports อยู่ที่ `libnsm161.so`, `libnsmem.so` (ตัวละ 16) และ `libs61.so`, `libshv.so` (ตัวละ 9) ดู `native/NATIVE-ELF-ANALYSIS.md`
- REA `.exit = 0` แปลว่าเรียกเครื่องมือไม่ error เท่านั้น ผล JNI bindings คือ 34 รายการ: matched 0, ambiguous 16, unknown 18

## เป้าหมายปลายทาง: Reconstruct → Restore → Clean Source Repository
- ห้ามหยุดที่การ decompile: เป้าหมายคือ Source Code Reconstruction & Restoration ที่นำไปพัฒนาต่อได้จริง
- แยกทุกส่วนเป็น 3 สถานะ: `recovered` (กู้จาก APK/DEX/Smali/Resources/Native ได้), `reconstructed` (สร้างใหม่จากหลักฐาน/ความน่าจะเป็น), `unknown` (ยังไม่มีหลักฐานพอ); ห้ามนำโค้ดที่คาดเดามาอ้างว่าเป็นต้นฉบับ
- ก่อนเขียนทดแทน ให้รวบรวมหลักฐานจาก call sites, JNI exports/imports, strings, resources, manifest, control flow, cross-references และ runtime behavior ถ้ามี; สร้าง implementation ที่สอดคล้องกับ API/ABI และบันทึกสมมติฐานกับ confidence
- ตรวจความเท่าเทียมกับ APK ต้นฉบับด้วย static comparisons และ tests ที่ทำได้; ฟังก์ชันที่ไม่มีหลักฐานให้ทำ stub/adapter ที่ปลอดภัยและบันทึก limitation แทนการแต่ง behavior แบบมั่นใจเกินจริง
- ผลลัพธ์สุดท้ายต้องเป็น clean project: source ที่จำเป็น, resources/assets ที่ runtime ต้องใช้, native binaries ที่ยังจำเป็น, build scripts/config, tests, README, architecture notes และ reconstruction manifest; ไม่รวม raw logs, tool downloads, caches, duplicate JADX/Apktool trees หรือรายงานขนาดใหญ่ใน repo หลัก
- เก็บ forensic/raw output และรายงานเต็มแยกเป็น `AnalysisReport`/archive เพื่อย้อนตรวจได้; clean repo ต้องไม่สูญเสียหลักฐานเพราะลบ raw files ก่อนตรวจครบ
- แยก `ModifiedProject` ปัจจุบัน (forensic/buildable Apktool decode + analysis) ออกจาก repo สะอาดที่สร้างใหม่; อย่าลดขนาดด้วยการลบไฟล์จากต้นฉบับก่อนยืนยันว่า runtime/build ไม่ต้องใช้
- ขนาด ModifiedProject ใหญ่กว่า APK เป็นเรื่องปกติได้ เพราะ DEX/Smali และ resources ถูกแตกเป็นไฟล์, assets/libs ไม่บีบอัด และมี JADX/analysis/logs เพิ่ม; ต้องวัดขนาดรายโฟลเดอร์และหาไฟล์ซ้ำก่อนตัดสินว่าเกินจำเป็น
- clean repo ควรมีขนาดเท่าที่จำเป็นต่อการ Build/Run; ไม่ตั้งเป้าบังคับให้เล็กกว่า APK เพราะ assets และ native libraries ที่จำเป็นอาจทำให้ใหญ่กว่า APK ได้
- สร้าง Repository ใหม่แบบ private โดยค่าเริ่มต้นเมื่อมี token/permission; ชื่อ repo ใช้ชื่อโปรเจกต์ที่ชัดเจนและไม่ทับ repo ต้นทาง; ตรวจ build/test จาก clean checkout ก่อนเผยแพร่

## งานปัจจุบัน: กู้คืน Source Project ให้ครบที่สุด
- Run #8 `Analyze Single APK (REA)` id `49315323581`, branch `main`, head `808dae5`; จบ `failure` เพราะ Ghidra step ใช้ `tr -c 'A-Za-z0-9_- '` ซึ่ง GNU tr ปฏิเสธ range (`range-endpoints ... reverse collating sequence order`); Build test ถูก skip ตาม implicit `success()` หลัง step ล้ม จึงยังไม่มีผลทดสอบ Apktool build
- เมื่อจบ ให้ `list_artifacts` ด้วย run id นี้ แล้วตรวจ `AnalysisReport`, `ModifiedProject`, `JADX-Java-Source` และ APK/XAPK ที่สร้างได้; อย่าถือว่า workflow success อย่างเดียวแปลว่า source ครบ
- ตรวจรายงานตามลำดับ `summary.md` → `analysis.json` → `build-status.json` → `logs/*.exit` และ `rea/*.exit`; จากนั้นตรวจ ZIP inventory และจำนวนไฟล์จริงใน `ModifiedProject/work/<name>`, `java-source/`, `analysis/native/`, `analysis/ghidra/`
- `work/<name>/` คือ FULL Apktool decode ที่แก้ไขและ Build ได้ (smali ทุก classes*.dex, resources, manifest, assets, lib ทุก ABI ตามที่อยู่ใน APK); `java-source/` คือ JADX output ที่สร้างกลับมาเพื่ออ่าน ไม่ใช่ source ต้นฉบับ และอาจไม่ครบแม้ APK decode/build ผ่าน
- Native `.so`: `native_elf_analysis.py` ให้เฉพาะ ELF metadata/symbols/strings ไม่ใช่ C/C++ source; workflow มี Ghidra headless แบบเลือกเปิด (`with_ghidra`, default false) เพื่อสร้าง pseudo-C/disassembly เพิ่ม ไม่ใช่ source ต้นฉบับ
- ถ้า input เป็น XAPK/APKS/APKM: workflow แกะ bundle เพื่อเลือก base และสร้าง analysis view แต่ `assemble_project.py` ระบุชัดว่า editable `work/` มี BASE APK เท่านั้น; splits ต้องตรวจจาก `bundle-info.json` และผล `ModifiedProject.xapk` แยกต่างหาก ห้ามอ้างว่าโปรเจกต์รวมทุก split แล้ว
- เป้าหมายที่ถูกต้องคือเก็บหลักฐาน/ไฟล์ที่กู้คืนได้ครบและทำให้ Build ซ้ำได้ ไม่ใช่รับประกันกู้ source ต้นฉบับ, comments, ชื่อตัวแปร หรือ native C/C++ เดิมกลับมาได้

## สถานะที่ต้องแยกให้ออก
- `HANDOFF.txt` อัปเดตแล้ว; ประวัติ SimCity ด้านล่างยังมีบันทึกเก่า อย่าใช้ข้อความเก่าแทนสถานะปัจจุบัน
- Tests Run #89 (`49315242859`) ผ่านบน `main` ที่ `808dae5`; commits `d3953e2` และ `a939fe8` เป็นเอกสาร handoff เท่านั้น
- Run #8 วิเคราะห์ APK ที่ `808dae5`; การเพิ่มเอกสารหลังเริ่ม run ไม่ได้เปลี่ยน input หรือผลของ run นั้น

## ข้อเสนอ (ยังไม่ได้ทำ รอเจ้าของ repo สั่ง)
1. `scripts/rea_android_batch.mjs`: เก็บใน `rea-tools.json` แค่ชื่อ tool ตอนนี้ไฟล์ใหญ่นี้ถูกคัดลอกเข้า ModifiedProject ด้วย
2. `analyzer/apkanalyzer/single.py`: สรุป JNI exports ของทุก lib ใน `summary.md`
3. เลิก vendor `rea-main/` (ต้องย้าย cache key ก่อน)
