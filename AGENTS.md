# AGENTS.md — อ่านก่อนเริ่มงาน

## กฎการทำงานบังคับ
- ก่อนทำงานทุกครั้ง ให้อ่าน `WORKING_PROTOCOL.md` ฉบับเต็มก่อน แล้วจึงอ่าน `AGENTS.md` และ continuation update ล่าสุดท้าย `HANDOFF.txt`
- `WORKING_PROTOCOL.md` เป็นข้อบังคับด้านการตัดสินใจและการลงมือทำ: ต้องตรวจงานซ้ำ/งานที่กำลังรันอยู่ก่อน, เลือกงานที่พาไปสู่เป้าหมายหลัก, ไม่เพิ่มขั้นตอนที่ไม่คุ้ม, และรายงานตามหลักฐานเท่านั้น
- ห้ามเริ่ม workflow/build/test ใหม่ หากยังไม่ได้ตรวจว่ามี run หรือ artifact เดิมที่ตอบโจทย์อยู่แล้ว
- หลังมีความคืบหน้าที่เปลี่ยนสถานะจริง ต้องอัปเดต `HANDOFF.txt` ใน session เดียวกัน พร้อมหลักฐานและ next action เพียงข้อเดียว

> **Mandatory:** Read [`WORKING_PROTOCOL.md`](WORKING_PROTOCOL.md) before acting, then read this file and the latest continuation update in `HANDOFF.txt`. The protocol governs all AI agents working in this repository.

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


## CONTINUATION UPDATE — 2026-12-16 (READ THIS FIRST)
- User explicitly says continue from the original APK project in `Freed1680/APKde` under account `Freed1680`; do not switch the source of truth to `tanakorn1680/V`. The latter is a separate later working repo and is not the authoritative original APK input.
- Latest verified source run: Analyze Single APK run #25, id `49607100021`, commit `d32966a`, completed success. Input is `launcher.apk`. Apktool decode, JADX, Build, Sign and APK verification succeeded (`BASE_DECODE=0`, `JADX_EXIT=0`, `BUILD_EXIT=0`, `APK_OK=true`). This run used `WITH_GHIDRA=false`; it is NOT native recovery. CleanSourceProject was correctly skipped because required native recovery outputs are incomplete. ModifiedProject artifact id `16912740561` (66,569,767 bytes). Do not claim native source is recovered from this run.
- Native engine evidence remains: `e161.bin` and `e173.bin` are code-bearing ELF payloads, Build IDs match `libg161.so` and `libgtav.so`; prioritize analyzing these payloads rather than their stub .so wrappers. Previous Ghidra run #16 timed out on the two payloads; check current workflow/code and newer runs before repeating expensive analysis. Preserve artifact/report provenance.
- Separate destination remains private `Freed1680/launcher-source-reconstruction`. Its current repo brief showed only README + workflow (2 files, about 5.1 KB); it does NOT currently contain the clean source tree. Its importer references artifact `16796333885` from run `49356896092`, expiring 2026-12-28; verify that artifact still exists and is the correct validated CleanSourceProject before import. Never assume the source has already been imported.
- LANGUAGE DECISION / cross-agent notice: user is evaluating Rust vs C/C++. Preferred proposal is a hybrid architecture, not a forced full-language rewrite: Rust for newly reconstructed modules where memory safety/concurrency benefit; retain C/C++ ABI/JNI/graphics/engine integration where existing interfaces or recovered evidence require it; Kotlin for Android UI; CMake/Android NDK for native build orchestration; Python for analysis tooling. This is a proposal only, NOT an approved wholesale migration and NOT evidence that original engine was written in Rust. Do not mechanically translate Ghidra pseudocode into Rust/C++ and label it recovered source. Keep provenance states `recovered`, `reconstructed`, `unknown`; record assumptions/confidence and test ABI/behavior. First inspect JNI exports, call sites, ELF payloads, symbols/strings and dependencies, then choose module boundaries based on evidence. If one language must be chosen for compatibility with existing native interfaces, C/C++ is the lower-risk integration baseline; Rust can be introduced module-by-module through stable C ABI.
- All AI agents working on this task must read this update and coordinate through this file before editing. Do not create duplicate source trees or change project scope independently. Next action: inspect latest APKde Actions runs and native-analysis workflow state, then continue native payload recovery from the original `launcher.apk`.

## CONTINUATION UPDATE — launcherV2 source of truth (2026-12-16)
- User correction: `launcherV2.apk` is the latest authoritative original APK in release `Input_APK`. Treat `launcher.apk` as a legacy/reference build only; do not dispatch future primary analysis against it.
- Run #29 (`49731474249`, commit `ff1d5d1`) definitively used `launcherV2.apk`, SHA-256 `496cf8444b026ad5d7ff065e629161bedd48fe952ff19991550c969b23e31744`, package `com.thegwchr.fuzzy`, arm64-v8a, 5 DEX. Apktool decode, JADX, APK build, signing and verification passed (`BASE_DECODE=0`, `JADX_EXIT=0`, `BUILD_EXIT=0`, `APK_OK=true`). It used `WITH_GHIDRA=false`; therefore it did not recover engine pseudocode.
- Run #29 artifacts: AnalysisReport `16968621357`, ModifiedProject `16968014740` / ModifiedProject-apk `16968621405`, JADX-Java-Source `16968099505`, and CleanSourceProject `16968471776`. The CleanSourceProject manifest explicitly reports `native_pseudocode_files=0` and `native_function_indexes=0`; it is an editable Apktool/Smali workspace, not a completed native clean-source delivery. Do not import it as a complete native reconstruction.
- Verified V2 engine payloads directly from the Run #29 CleanSourceProject archive:
  - `work/launcherV2/assets/engine/e161.bin`: 54,813,448 bytes, SHA-256 `5642793b0f6c9e254afa35a528b038c6ace5f878e6f29f07a43f3921694899e0`, GNU Build ID `40ee2db13beb1504dd8652e743153dff06e46a9d`.
  - `work/launcherV2/assets/engine/e173.bin`: 54,989,376 bytes, SHA-256 `84aba54f079ea7bc8d1412a2df488c09f92572ae052da96df099936ef2afb1f6`, GNU Build ID `46cdde8e7217738c7749f76a787b5c74c9f4ef25`.
  - These Build IDs match the earlier launcher.apk Ghidra payloads, but the payload bytes are not identical: executable PT_LOAD segments differ by 26 bytes each, inside `FUN_0307131c` (e161) and `FUN_030933d4` (e173). Treat old pseudocode as reference only; Run #30 must analyze launcherV2 directly. The strict repackage workflow verifies both Build IDs and exact V2 payload SHA-256 values.
- Run #30 (`49741649306`) was dispatched with `launcherV2.apk`, `native_lib=all`, `with_jadx=true`, `with_ghidra=true`, `publish_repo=false`. Latest check: still `in_progress`, Ghidra engine-payload step running, no artifacts yet. Do not start a duplicate expensive analysis; inspect its final report/artifacts when it settles.
- Direct PT_LOAD comparison: earlier launcher.apk payloads have SHA-256 `a7fce82dd9c89a9f38b8dd86ea4fc6d7a84471bd56001367dbc5639aa43a46db` (e161) and `ca0aedc70d0de424fc232fa64da4d80ca824526a1e75ec3733b05f610b774e35` (e173), while V2 hashes are recorded above. The matching Build IDs do not imply identical bytes; executable differences are confined to the two 336-byte functions named above. Keep Run #30 running; do not cancel or substitute old pseudocode.
- Complete NativeStringDump artifact `16972648479` (run `49743687628`) confirms all 16,136 `libg161.so` strings and all 16,395 `libgtav.so` strings were captured without truncation. ROS-specific research is being handled by the separate targeted extraction workflow; coordinate through its findings rather than duplicating that investigation.
- New JNI reconstruction: `nativeSetDisplayRefreshRate(float)` and `nativeSetTextInputVisible(boolean)` are exact no-op bodies in both e161 and e173 pseudocode (4-byte functions in each). Their descriptors are confirmed in V2 `GTAVNativeActivity.smali`. The C++ implementations are reconstructed high-confidence stubs, not original source, and are not linked into the shipping APK.
- Verification: Tests Run #197 (`49746053239`) passed all 173 tests, including host execution of the two reconstructed JNI handlers. Native Reconstruction ABI / NDK Build Run #7 (`49746053093`) passed; both reconstructed handlers and the JNI ABI contract compile for `arm64-v8a` with NDK 27.2.12479018. This is compile/test evidence only, not a full game APK or runtime test.

- Clean-source packaging correction: `scripts/package_clean_source.py` now always includes the independent native workspace (CMake, JNI header, reconstructed sources, tests and README), preserves Ghidra output in a separate export README, and validates under the actual sole `work/<apk-root>/...` path instead of hard-coding `launcher`. Run #203 (`49746819571`) passed the new no-Ghidra and launcherV2 strict-validation tests.
- Added `.github/workflows/repackage-clean-source.yml`: it reuses a completed run's `ModifiedProject` artifact, verifies the exact V2 e161/e173 Build IDs, packages with current strict validation, checks the native workspace files, and uploads a validated `CleanSourceProject` artifact. Run #204 and Run #205 (`49747107663`) tests passed; the repackage workflow YAML expression fix is verified.
- Run #30 (`49741649306`) remains `in_progress` at latest check. Once its ModifiedProject artifact is available, run `Repackage Clean Source` with source_run_id `49741649306`; do not rerun the expensive Ghidra analysis. Its original workflow revision predates the V2 packaging-path fix, so do not rely on its CleanSourceProject output.
- APK delivery constraint from the user: the final rebuilt APK must install side-by-side as a separate app (must not overwrite the original package), and the Custom Server settings/features must be retained and integrated into the main build. Do not present or ask the user to install a same-package test APK as the final deliverable; verify the package/application identity and Custom Server settings before release.
- Latest validation: Tests Run #206 (`49748059108`) passed after the V2 exact-SHA workflow check was added; Native Reconstruction ABI / NDK Build Run #10 (`49748217726`) passed and compiled both `gtav_jni_abi_contract` and `gtav_jni_reconstructed_handlers` for arm64-v8a. Repackage workflow YAML and package tests are green, but the repackage workflow has not yet run against a real Ghidra artifact.
- Keep the hybrid language direction as a design proposal, not a rewrite mandate: C/C++ remains the JNI/NDK integration baseline; Rust may be introduced module-by-module behind a stable C ABI only where evidence and tests justify it.
- All agents must read this update before editing. Avoid duplicate source trees, avoid repeating the ROS extraction already in progress, and never claim native recovery complete until the Ghidra indexes, manifest, clean-checkout build and runtime behavior are verified.
