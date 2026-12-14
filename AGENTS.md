# AGENTS.md — อ่านก่อนเริ่มงาน

ตรวจเมื่อ 2026-12-14 ที่ head `9cfb35c` (สถานะ source reconstruction, artifact privacy และ Ghidra timeout budget)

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
- Run #9 id 49316923807 success: Full Apktool decode, JADX, native ELF inventory, Build APK, Sign และ Verify ผ่าน.
- Run #14 id 49319285780 success: Ghidra .so pseudocode 5,300 functions / 4.53 MB; แต่ libgtav.so และ libg161.so เป็น metadata stubs เพราะ executable LOAD FileSiz=0 และ body_addresses=1.
- หลักฐาน: assets/engine/e161.bin และ e173.bin เป็น ELF payload ประมาณ 55 MB; Build ID ตรงกับ libg161.so และ libgtav.so และมี executable LOAD ที่มี file-backed bytes.
- Run #15 id 49322926099: Ghidra path ซ่อนทำให้ Ghidra ปฏิเสธ project; ไม่มีผลวิเคราะห์. ห้าม import artifact รอบนี้.
- Run #16 id 49324354624: Ghidra path ถูกแล้วและ .so วิเคราะห์ได้ แต่ e161.bin/e173.bin ถูก shell timeout 30 นาที (exit 124); Build/Sign ถูก skip. Artifacts: AnalysisReport 16781773702, ModifiedProject 16781023822, JADX 16782044477; ไม่มี CleanSourceProject.
- Commit 4125fb8 เพิ่ม job timeout 360 นาที, timeout engine payload 120 นาที/ไฟล์ và Ghidra analysisTimeoutPerFile 6900 วินาที; .so ใช้ 30 นาที. Tests #124 id 49340553801 ผ่าน.
- Run #17 id 49340641785 กำลังทำงานด้วย budget ใหม่; รอผล Ghidra และ validation ก่อนสร้าง Clean Source.
- ExportNativeReport.java จำกัด 5,000 functions / 20 MiB ต่อ binary; function-index.tsv เก็บ body_addresses. package_clean_source.py มี --require-native เพื่อปฏิเสธแพ็กเกจเมื่อ engine pseudocode ไม่ครบ.
- Workflow ยังเก็บ ModifiedProject.zip และ AnalysisReport เมื่อ native recovery ล้ม แต่ไม่อัปโหลด CleanSourceProject ที่ไม่ผ่าน validation. Ghidra pseudocode เป็น reconstructed output ไม่ใช่ original C/C++ source.
- Repo ใหม่ Freed1680/launcher-source-reconstruction เป็น Private; import-source.yml รับ temporary signed artifact URL, ตรวจ ZIP/manifest/native README/Apktool tree แล้ว commit เข้า main. ยังไม่ได้ import.
- หลัง Run #17 ผ่าน: ตรวจ manifest, engine build-ID map และ pseudocode; ดาวน์โหลด artifact ผ่าน GitHub connector เพื่อรับ signed URL ชั่วคราวแล้ว dispatch importer; ห้ามส่ง URL ลง commit/log/ไฟล์.
- ZIP เคยอยู่ใน Release สาธารณะชั่วคราว แต่ลบแล้วและตรวจรายการ Release ว่าไม่เหลือ; ห้ามนำ Clean Source กลับไปไว้ใน public Release.
- EXPORT_GITHUB_TOKEN ไม่มี; publish_repo=false. ไม่สร้าง repo อัตโนมัติจาก workflow.
- หลัง import ต้องทดสอบ clean checkout/build ก่อนส่งมอบ. REA ADB/device, Frida/runtime instrumentation และ interactive Ghidra/Hopper/IDA ยังไม่ทำเพราะต้องมี device/session/provider.
- เมนูเทรนเนอร์ยังเป็น template ใน project-template/trainer-menu/; ไม่ได้อ้างว่า REA สร้างเมนูให้เอง.
## ข้อเสนอ (ยังไม่ได้ทำ รอเจ้าของ repo สั่ง)
1. `scripts/rea_android_batch.mjs`: เก็บใน `rea-tools.json` แค่ชื่อ tool ตอนนี้ไฟล์ใหญ่นี้ถูกคัดลอกเข้า ModifiedProject ด้วย
2. `analyzer/apkanalyzer/single.py`: สรุป JNI exports ของทุก lib ใน `summary.md`
3. เลิก vendor `rea-main/` (ต้องย้าย cache key ก่อน)
