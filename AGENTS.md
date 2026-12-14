# AGENTS.md — อ่านก่อนเริ่มงาน

ตรวจเมื่อ 2026-12-14 ที่ head `47d8f23` (สถานะ source reconstruction และ clean packaging อัปเดตหลัง Run #9; Run #14 ยังอ้างอิง commit เก่ากว่า)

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
- Run #9 id 49316923807 จบ success: Full Apktool decode, JADX, native ELF inventory, Build APK, Sign และ Verify ผ่าน.
- Run #14 id 49319285780 จบ success: Ghidra pseudocode 5,300 functions / 4.53 MB จาก .so; แต่ libgtav.so และ libg161.so เป็น metadata stubs เพราะ executable LOAD FileSiz=0 และ body_addresses=1 ทุกฟังก์ชัน.
- หลักฐานสำคัญ: work/launcher/assets/engine/e161.bin และ e173.bin เป็น ELF payload ประมาณ 55 MB; Build ID ของ e161.bin ตรงกับ libg161.so และ e173.bin ตรงกับ libgtav.so. .bin มี executable LOAD ที่มี file-backed bytes.
- Run #15 id 49322926099 Build/Sign/Verify ผ่าน แต่ Ghidra ไม่มี pseudocode: Ghidra ปฏิเสธ project path .ghidra-projects เพราะ path element ขึ้นต้นด้วยจุด; ghidra.exit=1 ทั้ง 17 binaries. CleanSourceProject artifact และ release asset จาก Run #15 ไม่สมบูรณ์ ห้าม import.
- Commit addbf120 แก้ Ghidra project root เป็น $GITHUB_WORKSPACE/ghidra-projects และตรวจผล engine outputs; ต้องมี exit=0, .c, function-index.tsv และอย่างน้อย 100 functions ที่ body_addresses > 1 ใน e161.bin/e173.bin.
- ExportNativeReport.java เพิ่มเพดาน 5,000 functions / 20 MiB ต่อ binary; index ใช้ body_addresses. package_clean_source.py รองรับ --require-native; เมื่อใช้กับ workflow ที่เปิด Ghidra จะปฏิเสธ Clean Source หาก engine output ไม่ครบ.
- Workflow package ยังเก็บ ModifiedProject.zip และ AnalysisReport ไว้แม้ native recovery ล้ม แต่จะไม่สร้าง/อัปโหลด CleanSourceProject.zip ที่ขาด engine pseudocode.
- Repo ใหม่ Freed1680/launcher-source-reconstruction เป็น Private แล้ว; มี import-source.yml สำหรับดาวน์โหลด CleanSourceProject.zip จาก release Input_APK แล้ว commit. ยังไม่ dispatch importer.
- Run #16: ใช้ with_ghidra=true และ publish_repo=false; ตรวจ Build ID map, exit codes, meaningful body_addresses, C pseudocode และ CleanSource contents ก่อน dispatch importer.
- หลัง import ต้องยืนยัน build.yml จาก clean checkout ผ่านจริง; ห้ามถือว่าการสร้าง repo หรือการอัปโหลด ZIP เท่ากับส่งมอบสำเร็จ.
- EXPORT_GITHUB_TOKEN ไม่มีใน Run #14; ใช้ GITHUB_TOKEN contents: write อัปโหลด archive ไปยัง release Input_APK แทน.
- Tests #114, #115, #116 ผ่าน; #117 ตรวจ packaging gate.
- Native ELF inventory เป็น metadata/symbols/strings ไม่ใช่ C/C++ source; Ghidra pseudocode เป็น reconstructed output ไม่ใช่ original source.
## ข้อเสนอ (ยังไม่ได้ทำ รอเจ้าของ repo สั่ง)
1. `scripts/rea_android_batch.mjs`: เก็บใน `rea-tools.json` แค่ชื่อ tool ตอนนี้ไฟล์ใหญ่นี้ถูกคัดลอกเข้า ModifiedProject ด้วย
2. `analyzer/apkanalyzer/single.py`: สรุป JNI exports ของทุก lib ใน `summary.md`
3. เลิก vendor `rea-main/` (ต้องย้าย cache key ก่อน)
