# AGENTS.md — อ่านก่อนเริ่มงาน

ตรวจเมื่อ 2026-12-14 ที่ head `3cea8ef` (สถานะ source reconstruction และ clean packaging อัปเดตหลัง Run #9; Run #14 ยังอ้างอิง commit เก่ากว่า)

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
- Run #9 id 49316923807 ที่ commit a7d5df4 จบ success: Full Apktool decode, JADX, native ELF inventory, Build test APK, Sign และ Verify ผ่าน. Verify ยืนยัน ZIP CRC, manifest, DEX 5 ชุด, signature v1/v2+ และ package com.thegwchr.fuzzy.
- Run #9 Ghidra step ไม่ได้ส่งออก pseudocode: log พบ Directory not found ในโฟลเดอร์ ghidra-projects และ archive ไม่มี functions-and-pseudocode.c; อย่าถือว่า step conclusion success เท่ากับมี native decompile.
- ตรวจ ModifiedProject.zip จริง: 1,823 ไฟล์ / 411.2 MB unpacked; work/ 202.4 MB, java-source/ 194.8 MB, analysis/ 13.8 MB. พบ duplicate bytes ข้าม work/ และ java-source/ 192.7 MB.
- JADX output มี Java 136 ไฟล์ (~1.8 MB); java-source/resources/ มี APK resources/assets/libs ซ้ำกับ work/ จึงตัดออกได้ใน clean package โดยไม่แก้ forensic ModifiedProject.
- scripts/package_clean_source.py สร้าง CleanSourceProject จาก ModifiedProject โดยเก็บ full Apktool work tree, Java .java, build workflow/scripts, keep lists, metadata และ source index; raw reports แยกไว้ใน AnalysisReport. ทดสอบกับ Run #9 tree: 136 Java files, extracted clean tree 204.95 MB, ZIP test 66.3 MB.
- Workflow analyze-single.yml เพิ่ม CleanSourceProject artifact และ publish เฉพาะ clean workspace; repo เป้าหมาย launcher-source-reconstruction, private. EXPORT_GITHUB_TOKEN ต้องมี create-repo + contents write; ถ้าไม่มีจะอัปโหลด artifact อย่างเดียว.
- Run #14 id 49319285780 เริ่มที่ commit e5777e5 ก่อน Ghidra workspace fix และ repo update guard; ตรวจผลก่อนตัดสินว่าจบ.
- Commit 052acabb แก้ Ghidra path ให้ใช้ $GITHUB_WORKSPACE/.ghidra-projects พร้อมตรวจ directory/write permission. Tests Run #99 id 49319699395 ผ่าน.
- Commit 44fd6de เพิ่มการ push update ไปยัง repo เดิมถ้ามีอยู่แล้ว เพื่อให้ run ถัดไปแก้ไข repo เดิมแทนการสร้างชื่อซ้ำ.
- Run #9 artifacts: ModifiedProject id 16768082437, ModifiedProject-apk id 16768282466, JADX-Java-Source id 16768247495, AnalysisReport id 16768242281; หมดอายุ 2026-12-28.
- Native ELF inventory คือ metadata/symbols/strings ไม่ใช่ C/C++ source; Ghidra pseudocode ยังต้องยืนยันว่ามี functions-and-pseudocode.c และ function-index.tsv ก่อนรายงานว่ากู้ได้.
- Source code classification ต้องแยก recovered / reconstructed / unknown; JADX Java และ Ghidra pseudocode เป็น reconstructed output ไม่ใช่ original source.

## ข้อเสนอ (ยังไม่ได้ทำ รอเจ้าของ repo สั่ง)
1. `scripts/rea_android_batch.mjs`: เก็บใน `rea-tools.json` แค่ชื่อ tool ตอนนี้ไฟล์ใหญ่นี้ถูกคัดลอกเข้า ModifiedProject ด้วย
2. `analyzer/apkanalyzer/single.py`: สรุป JNI exports ของทุก lib ใน `summary.md`
3. เลิก vendor `rea-main/` (ต้องย้าย cache key ก่อน)
