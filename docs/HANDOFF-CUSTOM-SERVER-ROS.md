# HANDOFF — Custom Server / ROS Online Integration

> **ขอบเขตไฟล์นี้:** handoff เฉพาะงานเชื่อมต่อเกมกับเซิร์ฟเวอร์ที่ผู้ใช้ดูแลเอง (GWSC + ROS/transaction service) เท่านั้น  
> **ห้ามสับสนกับ:** HANDOFF.txt หลักซึ่งครอบคลุมงาน APK/source reconstruction โดยรวม และ docs/NATIVE-ROS-INVESTIGATION.md ซึ่งเป็นบันทึกผล reverse engineering เชิงเทคนิค  
> **ให้ AI/agent ทุกตัวอ่านไฟล์นี้ก่อนเริ่มงานหรือแก้ไขไฟล์ใน scope นี้** และอัปเดตไฟล์นี้ทุกครั้งที่มีความคืบหน้าที่ตรวจสอบได้

**อัปเดตล่าสุด:** 2026-12-18  
**Repo หลัก:** Freed1680/APKde, branch main, account Freed1680  
**เป้าหมายผู้ใช้:** ให้เกมเชื่อมต่อ Online ผ่านเซิร์ฟเวอร์ที่ผู้ใช้ดูแลเอง

## 1. กติกาการทำงานร่วมกัน (สำคัญ)

1. ก่อนทำงาน ให้อ่านไฟล์นี้ก่อนเสมอ และอ่าน AGENTS.md รวมถึง docs/NATIVE-ROS-INVESTIGATION.md เมื่อจำเป็นต้องใช้หลักฐานระดับ repo/native.
2. ไฟล์นี้เป็น handoff เฉพาะงาน Custom Server/ROS เท่านั้น อย่านำสถานะงาน source reconstruction, APK merge, trainer หรือ repo อื่นมาปะปน.
3. ทุกครั้งที่ได้ความคืบหน้าใหม่ ให้แก้ไขส่วน สถานะล่าสุด, หลักฐานที่ยืนยันแล้ว, สิ่งที่ยังไม่ทราบ, และงานถัดไป ในไฟล์นี้ใน commit เดียวกับงานเอกสารที่เกี่ยวข้องถ้าทำได้.
4. แยกข้อเท็จจริงเป็น CONFIRMED, INFERENCE, UNKNOWN; ระบุ build/version, address, artifact/run ID และไฟล์หลักฐาน. ห้ามเลื่อน inference เป็น confirmed โดยไม่มีหลักฐานใหม่.
5. ห้ามอ้างว่า Online ใช้งานได้, ROS API สมบูรณ์, หรือ build/test ผ่าน หากยังไม่มีผลยืนยันจริง.
6. อย่าแก้ Worker ให้รองรับ endpoint ที่เดาจากชื่อ symbol หรืออย่าสร้าง URL/schema เองก่อนกู้ contract จาก client.
7. เป้าหมายคือ compatibility กับบริการ custom ที่ผู้ใช้ได้รับอนุญาตให้ดูแล; ห้าม patch เพื่อปิดหรือข้ามระบบป้องกัน.
8. ถ้าต้องทำงานคนละ repo ให้ยืนยัน repo/branch/source of truth ก่อน ห้ามย้าย source of truth เอง.

## 2. ขอบเขตและภาพรวมสถาปัตยกรรม

- Android launcher ทำ login กับ GWSC API และรับ game-launch ticket.
- Launcher ส่ง ticket ให้ Native Activity ผ่าน environment GTAV_LAUNCH_TOKEN; ส่ง email ผ่าน GTAV_LAUNCH_EMAIL.
- Launcher สร้าง argument -rosHost=<server-host>.
- ปัจจุบัน host ที่เลือกถูกใช้สองหน้าที่:
  - GWSC API: https://<host>/gwsc/api...
  - Native Engine option: -rosHost=<host>
- Repo Worker Xddx1680/gwsc ปัจจุบันแสดง route สำหรับ /gwsc/api/ และ forward ไป Supabase RPC gwsc_api; ยังไม่มีหลักฐานว่า Worker ให้บริการ ROS transaction endpoints.
- ต้องแยกความเข้าใจระหว่าง **RAGE Cloud URL host ที่อ่านจาก -rosHost** กับ **transaction hostname ที่อ่านจาก service-scoped ROS Access Info store** จนกว่าจะพิสูจน์ data-flow เชื่อมกันโดยตรง.

## 3. สถานะหลักที่ยืนยันไว้ (2026-12-16)

### Launcher / Ticket

- **CONFIRMED:** Login และรับ ticket จาก GWSC ผ่าน /game-launch ได้; ผู้ใช้รายงานว่าเข้าเกมได้แล้ว ไม่ต้องให้ผู้ใช้ login ซ้ำเพื่อทดสอบเส้นทางเดิม.
- **CONFIRMED:** Ticket ถูกส่งเข้า Native Activity เป็น GTAV_LAUNCH_TOKEN; email เป็น GTAV_LAUNCH_EMAIL.
- **CONFIRMED:** -rosHost=<host> ถูกเพิ่มใน launch arguments.
- **CONFIRMED (static pseudocode, e161/e173):** native manager routine `FUN_02d44970` (e161) / `FUN_02d6578c` (e173) อ่าน `GTAV_LAUNCH_EMAIL` และ `GTAV_LAUNCH_TOKEN`, ตรวจว่าทั้งคู่มีค่า, คัดลอกลง object ภายใน และส่ง object เข้า task/manager queue (`FUN_02d6eda4` / `FUN_02d8fbc0`); จากนั้น unset environment variables. **UNKNOWN:** object type, remote request/response และการเชื่อมต่อกับ service-scoped Access Info store ยังไม่ยืนยัน.

### Native option parser และ rosHost

- **CONFIRMED:** Ghidra artifact run #12 id 49827616143, artifact 17014946561 กู้ pseudocode ของ e161 FUN_02926054 ได้. เป็น native option parser ที่อ่าน linked-list option registry, รองรับ -name=value และ -name value, แล้วเก็บค่าลง value slot.
- **CONFIRMED:** rosHost ถูก register ใน option registry ทั้ง e161 และ e173.
  - e161 name DAT_047b0048, value slot DAT_047b0050.
  - e173 name DAT_047e5448, value slot DAT_047e5450.
- **CONFIRMED:** ทั้ง e161 และ e173 มี URL construction functions ที่อ่าน rosHost slot และใช้ fallback literal roscaelifer.thevakhovske.eu.org เมื่อไม่มีค่า. จึงยืนยันได้ว่า -rosHost มีผลต่อ RAGE Cloud URL host selection.
- **CONFIRMED:** rlrosdomainenv เป็น option ที่ register เช่นกัน และ e161 consumer FUN_02d4b198 แปลงค่า rage, dev, cert, prod, cert2, ci-rage เป็น internal selector; semantics ของ selector ยังไม่ครบ.
- **ห้ามสรุป:** ยังไม่มีหลักฐานว่าการส่ง -rosHost อย่างเดียวจะเปลี่ยน hostname ของทุก GameTransactionBaseHttpTask.

### Native ROS transaction / Access Info

- **CONFIRMED:** e173 GameTransactionBaseHttpTask::GetServiceName() คืน GameTransactions.asmx; GetServerAppName() คืน GamePlayServices; content type เป็น application/text.
- **CONFIRMED:** GetServicePath() ประกอบ path แบบ dynamic จาก global/field/virtual method results; ยังไม่ทราบความหมายและลำดับเชิง semantic ของทุก segment.
- **CONFIRMED:** GetUrlHostName() เรียก rage::rlRosServiceAccessTokenStore::GetAccessInfoForService(serviceIndex) และใช้ hostname จาก Access Info เมื่อข้อมูล valid. นี่เป็นเส้นทาง host ของ transaction ที่แยกจากการอ่าน rosHost slot.
- **CONFIRMED:** Transaction task endpoint method names ที่พบ: SessionStart, SessionRestart, UpdateData (heartbeat), GetCatalog, GetBalance. เป็น operation names ไม่ใช่ URL เต็ม.
- **CONFIRMED (static pseudocode, e161/e173):** `GameTransactionSessionMgr::InitManager` เรียก helper `FUN_02d8d4ac` (e161) / `FUN_02dae2c8` (e173) เมื่อ service Access Info ยังไม่พร้อม. Helper สร้าง `rlHttpTask`, ใส่ service index, ใช้ helper-result global เป็น task context, ประกอบ task/config และเพิ่ม body field `ticket` จาก per-service buffer (`DAT_047950b8` e161 / `DAT_047ca4b8` e173) ก่อน enqueue request. เป็นหลักฐานว่ามี Access Info refresh/request path แยกตาม service; **ไม่ได้ยืนยัน** full URL/path, HTTP method, response schema หรือ writer ของ hostname/token.
- **CONFIRMED (static pseudocode, e161/e173):** `GameTransactionBaseHttpTask::ApplyServiceTokenHeader` มีสอง branch: `Authorization: RSACCESS token=` จาก Access Info record offset `+0x88`, หรือ `Authorization: GSTOKEN token=` จาก `GameTransactionSessionMgr::Get()` offset `+0xc0`. เงื่อนไขเลือก branch ยังไม่ได้ map กับความหมายเชิง semantic; ที่มา/การออก token ทั้งสองแบบยัง UNKNOWN.
- **UNKNOWN:** ความเชื่อมโยงระหว่าง environment `GTAV_LAUNCH_TOKEN` กับ per-service ticket buffers, วิธีที่ Access Info response ถูกแปลง/เขียนลง hostname/token record, และความเชื่อมโยงกับ helper-result globals `DAT_0479c3b8` / `DAT_047d17b8`. อย่าระบุว่า helper-result global คือ Access Info store.
- **UNKNOWN:** runtime semantics ของ `UsesGSToken`, `UseHttps`, service indices, full endpoint, HTTP verb mapping, request/response schemas และ TLS verification policy.
- ห้ามสรุปจากชื่อ NETWORK_HAVE_ROS_BANNED_PRIV ว่าเป็นตัวสร้าง ban notice; เป็นชื่อ privilege query เท่านั้น.

### ล่าสุดจาก Ghidra ROS Option Xrefs run #13

- **CONFIRMED:** Workflow Export Ghidra ROS Option Xrefs run id 49828491971 สำเร็จบน commit 9f1233c.
- Artifact: GhidraOptionXrefs, id 17013952765, ขนาด 200.8 KB, หมดอายุ 2026-12-30.
- มีไฟล์:
  - launcher/assets/engine/e161.bin/ros-host-result-xrefs.tsv
  - launcher/assets/engine/e173.bin/ros-host-result-xrefs.tsv
  - launcher/assets/engine/e161.bin/ros-host-result-functions.c
  - launcher/assets/engine/e173.bin/ros-host-result-functions.c
  - launcher/assets/engine/e161.bin/ros-host-init-helpers.c
- **CONFIRMED:** e161 rlInit เขียน global DAT_0479c3b8 (write refs at 0x02d43ca4, 0x02d43ccc); e173 rlInit เขียน DAT_047d17b8 (write refs at 0x02d64ac0, 0x02d64ae8).
- **CONFIRMED:** ทั้งสอง global มี read references จำนวนมาก รวมถึง Configure, GetSslCtx, transaction-related functions และ save/transaction functions. จึงเป็นข้อมูลสำคัญที่ถูกใช้กว้างใน runtime; แต่ XREF list เพียงอย่างเดียวยังไม่บอก struct layout หรือว่า global นี้เป็น ROS Access Info store.
- **CONFIRMED:** e161 helper FUN_02d21dfc และ FUN_02d21f40 ถูก decompile แล้ว; ทั้งคู่ล็อก mutex, ตรวจ state global, สร้าง object/descriptor ผ่าน FUN_02e7bbd0 โดยเขียน constants 0x10303 และ 0x1010303 ตามลำดับ. ยังไม่ทราบ type/ความหมายของ object เหล่านี้.
- **CONFIRMED (consumer sample, e161/e173):** e161 consumer FUN_02d7b314 สร้าง rlHttpTask, ประกอบ URL ผ่าน FUN_02d8c014 (เส้นทาง rosHost) แล้วเก็บ DAT_0479c3b8 ลง field this+0x738 ก่อนตั้ง ticket/groupId และ enqueue task. e173 UploadSingleplayerSave ทำรูปแบบคล้ายกัน: ประกอบ request ผ่าน virtual URL builder, เก็บ DAT_047d17b8 ลง this+0x738, สร้าง multipart/form-data ที่มี field ticket และส่ง task. สิ่งนี้ยืนยันว่า helper-result global ถูกใช้เป็น context/config field ของ HTTP task อย่างน้อยในเส้นทาง save/migration; **ไม่ได้ยืนยันว่า global นี้คือ rlRosServiceAccessTokenStore หรือเป็น transaction hostname store**.
- **CONFIRMED:** e161 และ e173 rlInit ตั้ง environment selector แยกต่างหาก: e161 DAT_0338c0cc, e173 DAT_033aea0c โดยใช้ table lookup หลังเรียก FUN_02d4b198 / FUN_02d6bfb4. ยังไม่รู้ความหมายของค่าภายในทั้งหมด.
- **CONFIRMED:** การแก้ `scripts/ghidra/ExportRosHostResultXrefs.java` เพื่อค้นหา transaction method symbols อยู่ใน commit `94d84aaac8b4e4c73b6b40b595195f51d571b189`; workflow run #14 id `49838949576` จบ `completed/success` และ artifact `GhidraOptionXrefs` id `17020011299` ถูกอัปโหลดสำเร็จ (203.1 KB; SHA256 `e01487ef9687ed3a8c694794493efdbf0d7e5440f344bb46b1fa60cc99105b65`).
- **CONFIRMED (log only):** e161 decompile log แสดง `GetServiceName` @ `027b2db4`, `GetUrlHostName` @ `027b2dd8`, `GetServicePath` @ `027b2ee8` และอีกคู่ @ `027b707c` / `027b7180` เป็น `RESULT_FLOW_DECOMPILE_OK`; e173 แสดง `GetServiceName` @ `027d0ecc`, `GetUrlHostName` @ `027d0ef0`, `GetServicePath` @ `027d1000` และอีกคู่ @ `027d5194` / `027d5298` เป็น `RESULT_FLOW_DECOMPILE_OK`.
- **CORRECTION:** pseudocode ของ transaction methods มีอยู่ในไฟล์ `ros-host-result-functions.c` ช่วงต้น (ประมาณบรรทัด 107–208); การค้นหา archive แบบ text search ก่อนหน้าไม่ครอบคลุมไฟล์ C ที่มีขนาดใหญ่ จึงทำให้รายงานว่าไม่พบเนื้อหาเมธอดคลาดเคลื่อน. Log และ pseudocode สอดคล้องกัน.
- **CONFIRMED (e161/e173 `GameTransactionBaseHttpTask::GetUrlHostName`):** service index ถูกอ่านจาก `this + 0x7c0`. e161 เทียบ index กับ `DAT_047972f8`, ตรวจสถานะ `DAT_04797ba4 == 3`, แล้วเลือก hostname buffer ที่ `DAT_047972fc`; e173 เทียบกับ `DAT_047cc6f8`, ตรวจ `DAT_047ccfa4 == 3`, แล้วเลือก buffer `DAT_047cc6fc`. ทั้งสองเวอร์ชันใช้ fallback `InvalidAccessInfo` เมื่อ service index/state ไม่ตรงหรือ byte validity ที่ offset `+0x88` หรือ byte แรกของข้อมูลเป็นศูนย์; เมื่อ valid จะคัดลอก hostname จากข้อมูลที่เลือกไปยัง output buffer. นี่เป็นหลักฐานตรงว่า transaction hostname ถูกเลือกจาก service-scoped Access Info ไม่ใช่การอ่าน `-rosHost` โดยตรง.
- **INFERENCE (field interpretation):** buffer ที่ `DAT_047972fc` / `DAT_047cc6fc` เป็นจุดเริ่มของ Access Info data และ `+0x88` เป็น validity byte ตามรูปแบบการอ่านใน pseudocode; ยังไม่ทราบ struct declaration, writer/populator, ความหมายของ state `3`, หรือการเชื่อมกับ ticket. อย่าตีความว่าเป็น token field โดยไม่มีหลักฐาน.
- **CONFIRMED (e161/e173 `GetServicePath`):** ทั้งสองเวอร์ชันประกอบ path ด้วย format `%s/%d/%s/%s/%s`; อ่าน context pointer จาก `DAT_047afdc0` (e161) หรือ `DAT_047e51c0` (e173), integer ที่ context `+0x10`, และ virtual method results จาก vtable offsets `0x90`, `0xa0`, `0x88`. ความหมายเชิง semantic และค่าจริงของแต่ละ segment ยัง UNKNOWN.
- **CONFIRMED (e173 rlInit):** pseudocode ใน artifact แสดง `rlInit` ตรวจ `DAT_047e5450` (ค่าที่เกี่ยวกับ rosHost option) แล้วเรียก `FUN_02d42c18()` เพื่อกำหนด `DAT_047d17b8`; ในอีก branch เรียก `FUN_02d42d5c()`. นี่เพิ่มหลักฐานว่า helper-result global ถูกสร้างจาก initialization path ที่มีเงื่อนไข แต่ยังไม่ระบุชนิด object หรือเชื่อมกับ `rlRosServiceAccessTokenStore`.
- **CONFIRMED (exporter change):** Commit `461615bb3837a10f2f1eaa53212e75fb7b317b01` เพิ่มการ export XREF ของ Access Info globals แยกไฟล์ `ros-access-info-xrefs.tsv` และ decompile function owners ลง `ros-access-info-functions.c` ทั้ง e161/e173; target fields e161 `047972f8`, `047972fc`, `04797ba4`, e173 `047cc6f8`, `047cc6fc`, `047ccfa4`. Repository Tests run #275 (`49870081372`) และ manual Tests #276 (`49870160515`) สำเร็จบน commit นั้น.
- **CONFIRMED (export runs):** ตรวจสถานะบน `main` แล้ว XREF runs #15 `49870101025` และ #16 `49870205389` จบ `completed/success` ทั้งคู่บน commit `461615b`. Artifacts `GhidraOptionXrefs` คือ `17033594215` และ `17034161234` ตามลำดับ (249.6 KB ต่อรายการ; หมดอายุ 2026-12-30). ทั้งคู่ใช้ exporter ก่อนแก้ escaping ใน `f90e9371c9e80e89f0de947a7cc92120d79d5a16`; ห้ามถือว่า TSV เป็น tab-delimited ที่ถูกต้องโดยไม่ตรวจรูปแบบ. Tests run #278 (`49870308911`) บน commit `f90e937` ยัง in progress ณ handoff update.
- **CONFIRMED (e173 Access Info state path):** Extract ROS Function Pseudocode run #9 (`49870364400`) สำเร็จ; artifact `ROSFunctionPseudocode` id `17033737152`. ใน `e173-ros-function-hits.txt` ส่วน `GetAccessInfoForService` / `rlRosServiceAccessTokenStore` พบ pseudocode 37 hits จาก body ที่อ้าง globals ชุดเดียวกัน (source pseudocode region ประมาณ 4252940–4253110). Body ตรวจ caller state `param_1[2]` (branch 3 และ 2), เทียบ service index กับ `DAT_047cc6f8`, ตรวจ cache state `DAT_047ccfa4` (ค่าที่เทียบกับ 3 และ 1), ตรวจ byte ใน record `DAT_047cc6fc` / `DAT_047cc784`, และมี guard `DAT_03f16720`. ใน path ที่ข้อมูลยังไม่พร้อม มีการ reset `DAT_047cc6f8`, `DAT_047ccfa8`, `DAT_047ccfa4`, lock/unlock และเรียก `FUN_02dae2c8(&DAT_047cc6f8)` ภายใต้เงื่อนไข `DAT_047ca738 == 0`; อีก path ใช้ `DAT_047ccf98` / `DAT_047ccf9c` และ lazy-init object ที่ `DAT_0373c3b8` (allocation size `0x1f70`).
- **INFERENCE (e173 state machine):** Body นี้น่าจะเป็น state/cache orchestration รอบ service-scoped Access Info lookup มากกว่าตัว writer ของ hostname/token. มันแสดงสถานะเรียกดู/refresh แต่ยังไม่แสดงจุดที่รับ response แล้วคัดลอก hostname/token ลง `DAT_047cc6fc`. อย่าตีความ `FUN_02dae2c8` ว่าเป็น network request จนกว่าจะตรวจ function body.
- **UNKNOWN:** ยังไม่ได้ระบุ function header/เจ้าของ body แบบชัดเจนใน excerpt ที่แยกได้, writer ของ hostname/token fields, หรือความเชื่อมโยงกับ `GTAV_LAUNCH_TOKEN`. e161 counterpart ยังต้องเทียบจาก artifact/XREF โดยตรง.
- **CONFIRMED:** Tests run #278 (`49870308911`) บน commit `f90e937` สำเร็จ. สถานะและ artifact ของ XREF runs #15/#16 ยืนยันในรายการด้านบน; ไม่ต้องรอทั้งสอง run อีก.
- **STATUS UPDATE:** runs #15/#16 จบสำเร็จและตรวจ artifact metadata แล้ว; ยังไม่มีหลักฐานในรายการ 50 runs ล่าสุดว่า XREF exporter หลังแก้ escaping ถูกรันใหม่. ผลวิเคราะห์เพิ่มเติมให้ยึดบันทึกที่ตามมาด้านล่าง และคงการแยก transaction hostname จาก RAGE Cloud `-rosHost` จนกว่าจะมีหลักฐาน data-flow โดยตรง.

### 2026-12-17 — การอ่าน artifact แบบแบ่งพาส

- ตรวจรายการ artifact `17033737152`: e161/e173 function hits มีขนาด 1.1/1.3 MB. ผลค้นก่อนหน้านี้ข้ามไฟล์ใหญ่ จึงใช้ผล zero matches ยืนยันว่าไม่มีไม่ได้.
- อ่านและกรองข้อความใน artifact `17033737152` ทั้ง `e161-ros-function-hits.txt` และ `e173-ros-function-hits.txt` แบบ offset ทีละ 90,000 ตัวอักษรจนถึงท้ายไฟล์. ทั้งคู่พบการอ่านและ reset state ของ Access Info; ไม่พบการเขียน hostname ที่ระบุชื่อ global ตรง ๆ ใน excerpts เหล่านี้. ไม่ใช่การค้น native binary หรือ pseudocode ทั้งหมด จึงยังตัด indirect writes ไม่ได้. ไม่พบ literal `GTAV_LAUNCH_TOKEN` ใน excerpts ที่ตรวจ.
- พาสถัดไป: ตรวจ XREF export สำหรับ writer โดยตรงและ indirect writes ผ่าน pointer ของ record; แยกจากผลค้น excerpts ข้างต้น. ให้แบ่งอ่านทีละช่วงพร้อมบันทึกตำแหน่งและผล ไม่สรุปว่าไม่มีจากไฟล์ที่ถูกข้าม.

### ตรวจต่อจาก Access Info XREF artifact 17034161234

- **CONFIRMED:** e173 ros-access-info-xrefs.tsv ระบุ FUN_027cc2e0 เป็น owner ที่เขียน globals และ FUN_02d6578c มี READ_WRITE ที่ state; e161 คู่เทียบ FUN_027ae1c8 และ FUN_02d44970.
- **CONFIRMED:** pseudocode FUN_027cc2e0 มีการเปลี่ยน state DAT_047ccfa4 และ reset DAT_047cc6f8; การเขียน state ไม่ใช่หลักฐานว่าเป็นผู้รับ hostname จาก network.
- **UNKNOWN:** ต้นทาง hostname/token และ indirect writes ยังไม่ยืนยัน ต้องตรวจ caller และ data flow ของ owner ต่อ ไม่สรุปว่าไม่พบ writer ทั้งหมด.

### ตรวจสถานะ workflow (2026-12-17)

- **CONFIRMED:** GitHub Actions XREF #15/#16 สำเร็จทั้งคู่; #15 artifact `17033594215`, #16 artifact `17034161234`. ตรวจเฉพาะสถานะและ metadata ไม่ได้รัน workflow ซ้ำหรือเปลี่ยนโค้ดเกม.
- **UNKNOWN:** ยังไม่ยืนยันรูปแบบ TSV จาก exporter ที่แก้ escaping แล้วจาก run ใหม่; ผลเดิมยังมีข้อจำกัดตามที่บันทึกไว้.

### ตรวจต่อ e173 state completion (2026-12-17)

- **CONFIRMED:** อ่าน `ros-access-info-functions.c` จาก artifact `17034161234` ครบ 165562 ตัวอักษรแบบแบ่งช่วง พบใน `FUN_02d6578c` เส้นทางที่ตั้ง `DAT_047ccfa4 = 3` และ reset `DAT_047ccfa8 = 0`; ก่อนหน้านั้นมีการอ่าน state และจัดการเวลา `DAT_047ccfa0`. ยังไม่ยืนยันคำสั่งคัดลอก hostname/token เพราะ pseudocode มี pointer/virtual calls.
- **CONFIRMED:** `ApplyServiceTokenHeader` ใช้ Authorization แบบ `RSACCESS token=` จาก record offset `+0x88` เมื่อ valid; อีก branch อ่าน `GameTransactionSessionMgr::Get()` offset `+0xc0` แล้วประกอบ `GSTOKEN token=`. ไม่ได้พิสูจน์ว่า token ทั้งสองมาจาก launcher.
- **NEXT:** ตรวจ data flow ใน `FUN_02d6578c` ก่อน state 3 โดยไล่ pointer destination และ virtual calls; เทียบ e161 `FUN_02d44970` จาก artifact เดียวกัน. ยังไม่แก้เกมหรือทดสอบ Online.

### เทียบ e161/e173 เพิ่มเติม

- **CONFIRMED:** อ่าน e161 `ros-access-info-functions.c` ใน artifact `17034161234` แบบแบ่งช่วง พบ `ApplyServiceTokenHeader` มีทั้ง `RSACCESS token=` และ `GSTOKEN token=` เช่นเดียวกับ e173. `FUN_02d44970` มีการตั้ง `DAT_04797ba4 = 3` สอดคล้องกับ state completion ของ e173 `FUN_02d6578c`.
- **UNKNOWN:** ยังไม่พบคำสั่งเขียน hostname/token ที่ระบุปลายทางตรงใน excerpts ที่ตรวจ; มี indirect calls จึงยังตัดความเป็นไปได้ของ indirect writes ไม่ได้. ไม่ได้ยืนยันต้นทางจาก launcher หรือ network.
- **NEXT:** ตรวจ helper `FUN_02d1fb00` และ counterpart e161 รวมถึง virtual call targets ที่รับ pointer ก่อน state completion เพื่อแยกการ copy/reset ออกจากการรับข้อมูลจริง. ไม่แก้เกมหรืออ้างผล Online.

### ตรวจชื่อ config ใน repo (2026-12-17)

- **CONFIRMED (ขอบเขตการค้น):** ค้น `GWSC_API_HOST` และ `ROS_SERVICE_HOST` ในไฟล์ข้อความที่เครื่องมืออ่านได้บน `main` พบเฉพาะเอกสาร handoff และ native investigation; ไม่พบชื่อทั้งสองในไฟล์ implementation ที่ค้นได้. เครื่องมือข้ามไฟล์ binary/เกิน 400 KB จำนวน 26 ไฟล์ จึงสรุปไม่ได้ว่า APK ไม่มี config ที่เทียบเท่ากัน.
- **UNKNOWN:** ยังไม่มี contract ของ ROS service ที่ยืนยันจากเอกสารหรือระบบทดสอบที่ได้รับอนุญาต จึงไม่เพิ่ม endpoint หรือเปลี่ยน config จากชื่อที่เสนอไว้.

### ตรวจรูปแบบ host จาก launcherV2 (2026-12-17)

- **CONFIRMED (static):** ModifiedProject artifact `16968014740` จาก run `49731474249` ใช้ launcherV2 SHA-256 `496cf8444b026ad5d7ff065e629161bedd48fe952ff19991550c969b23e31744`. ใน `java-source/com/thegwchr/fuzzy/LauncherActivity.java` บรรทัด 2732–2760 dialog trim ค่าและปฏิเสธ whitespace, `"` และ `/` แต่ไม่ได้ปฏิเสธ `?` หรือ `#`; `serverHost()` บรรทัด 2778–2780 คืนค่าที่เลือกหรือ default.
- **CONFIRMED (static):** `GwscClient.java` บรรทัด 172 และ 236–252 ต่อ `https://` + host + path โดย `configure` เก็บ host ตรง ๆ. Smali `LauncherActivity$98.smali` บรรทัด 176–182 ต่อ `-rosHost=` กับ host ที่ส่งเข้า callback; `LauncherActivity.smali` บรรทัด 10269–10271 และ 10330 แสดงการส่งค่าจาก `serverHost()`.
- **CONFIRMED (local check):** ทดสอบ regex เดียวกันและ `java.net.URL` บน JDK 21 ด้วยข้อมูลสมมติ โดยไม่เชื่อมเครือข่าย: `example.com` ได้ path `/gwsc/api`; ค่า `example.com?extra` หรือ `example.com#extra` ผ่าน dialog แต่ส่วน `/gwsc/api` กลายเป็น query/fragment ไม่ใช่ path. URL ที่มี `https://` หรือ `/` ถูก dialog ปฏิเสธ. นี่ไม่ใช่การทดสอบบน Android หรือหลักฐานว่าเป็นสาเหตุปัญหา Online.
- **UNKNOWN:** ยังไม่ทราบ host ที่ผู้ใช้กรอกจริงหรือพฤติกรรม transaction runtime. จึงไม่แก้ APK หรือเปลี่ยน config จากผลนี้. การอ่าน repo Worker ผ่าน account `Freed1680` ได้ Not Found; ผลตรวจด้วย account ที่ตรงกันอยู่ด้านล่าง.

### ตรวจ Worker และ RPC ที่เชื่อมอยู่ (2026-12-17)

- **CONFIRMED (repo):** อ่าน `Xddx1680/gwsc` บน `main` head `38a44db` ด้วย account `Xddx1680` ได้สำเร็จ. `src/index.js` รับเฉพาะ path ที่ขึ้นต้น `/gwsc/api/`; ส่ง method, path หลัง prefix, JSON body และ bearer token ไปยัง Supabase RPC `gwsc_api`. ไม่พบ route ROS แยกใน Worker เวอร์ชันที่อ่าน.
- **CONFIRMED (database metadata, read-only):** โครงการ Supabase ที่ตรงกับ config ของ Worker มี `public.gwsc_api(p_method text, p_path text, p_body jsonb, p_token text) -> jsonb`. พบ route literal `GET /friends`, `GET /info`, `GET /me`, `PATCH /me`, `POST /game-launch`, `POST /login`, `POST /logout`, `POST /logout-all`, `POST /register`. ไม่พบชื่อ `GameTransactions`, `GamePlayServices`, `SessionRestart`, `GetCatalog`, `GetBalance` ใน body ที่ตรวจ; มีการสร้าง JSON array และมีค่า 404 ในส่วนท้าย.
- **CONFIRMED (ขอบเขตการค้น):** ตรวจชื่อฟังก์ชันใน schema `public` แบบ read-only ด้วยรูปแบบชื่อ `ros`, `game_transaction(s)`, `gameplay` / `game_play` ที่คั่นด้วย underscore หรือขอบชื่อ ไม่พบชื่อที่ตรงรูปแบบนี้; ไม่ครอบคลุมชื่อรูปแบบอื่นหรือ schema อื่น.
- **LIMIT:** เป็นการอ่าน source/metadata ไม่ใช่การทดสอบ HTTP หรือยืนยันว่า Worker ที่ deploy ตรงกับ commit นี้. การค้น literal ไม่พิสูจน์ว่าไม่มี routing แบบ dynamic หรือบริการ ROS อื่น. ไม่เรียก RPC ที่อาจสร้าง session และไม่อ่านข้อมูลผู้ใช้/secret.
- **UNKNOWN:** ยังไม่มี ROS contract ที่ยืนยันได้หรือหลักฐานว่า transaction runtime ใช้ Worker นี้. ไม่ได้แก้ Worker, DB หรือ APK; source of truth ของงานนี้ยังเป็น `Freed1680/APKde` และ Worker เป็น repo ที่เกี่ยวข้องเท่านั้น.

### ตรวจ native launch-token และ Access Info refresh path เพิ่มเติม (2026-12-17)

- **CONFIRMED (static pseudocode, e161/e173):** ใน artifact `GhidraOptionXrefs` id `17034161234` (run `49870205389`), `FUN_02d44970` e161 และ `FUN_02d6578c` e173 มีโครงสร้างตรงกัน: อ่าน `getenv("GTAV_LAUNCH_EMAIL")` และ `getenv("GTAV_LAUNCH_TOKEN")`, ตรวจ non-null/non-empty, allocate object ขนาด `0xa58`, copy email/token ลง object offsets `0x6f0` / `0x755`, ตั้ง state, unset environment variables และ submit object ผ่าน `FUN_02d6eda4` (e161) / `FUN_02d8fbc0` (e173). นี่พิสูจน์ native consumer ของ environment ทั้งสองตัวใน static code; ไม่ได้พิสูจน์ว่า remote auth สำเร็จหรือ token ถูกแปลงเป็น RSACCESS/GSTOKEN.
- **CONFIRMED (static pseudocode, e173):** `GameTransactionSessionMgr::InitManager(int)` (`027ceb90`) เรียก `FUN_02dae2c8(&DAT_047cc6f8)` เมื่อ Access Info สำหรับ service index 0 ยังไม่ valid/ต้อง refresh. Helper body ใน `ros-host-result-functions.c` artifact เดียวกัน บรรทัด 10762–10968 สร้าง `rlHttpTask` ขนาด `0xe10`, กำหนด service index ที่ `this+0xdf0`, config/version field จาก `DAT_047d17f0` ที่ `this+0xdf4`, helper-result context ที่ `this+0x738`, เรียก task configure helper `FUN_02d9a3e0`, เพิ่ม field `ticket` จาก per-service buffer `DAT_047ca4b8 + serviceIndex*0xf00`, แล้ว enqueue ด้วย `FUN_02d8fbc0`.
- **CONFIRMED (cross-version):** e161 counterpart `FUN_02d8d4ac` ใน `ros-host-result-functions.c` บรรทัด 11057 เป็นต้น มีลำดับเดียวกัน: service-index field, config/version `DAT_0479c3f0`, context `DAT_0479c3b8`, per-service ticket buffer `DAT_047950b8 + serviceIndex*0xf00`, และ dispatch ผ่าน `FUN_02d6eda4`. ความสอดคล้องนี้ช่วยยืนยันว่าเป็น flow ที่มีในทั้ง e161/e173.
- **CONFIRMED (static pseudocode):** `ApplyServiceTokenHeader` e161 (`027b3928`) / e173 (`027d1a40`) เลือก Authorization header จากสองแหล่งตามผล virtual call: `RSACCESS token=` จาก service Access Info record `+0x88`, หรือ `GSTOKEN token=` จาก `GameTransactionSessionMgr::Get()` `+0xc0`. ยังไม่ทราบความหมายของ virtual predicate ที่เลือก branch และที่มาของค่าทั้งสอง.
- **UNKNOWN:** ยังไม่มีหลักฐานเชื่อม object ที่สร้างจาก launch environment เข้ากับ per-service ticket buffer (`DAT_047950b8` / `DAT_047ca4b8`); ยังไม่พบ writer ที่ยืนยันได้ของ hostname/token record หรือ response parser ที่เติม record. `FUN_02d9a3e0` ยังไม่ถูก map เป็น full endpoint/path และ task response handling ยังไม่ครบ.
- **LIMIT:** อ้างอิง pseudocode artifact `17034161234` จาก run #16; เป็น static Ghidra output ไม่ใช่ runtime trace หรือ HTTP capture. ยังไม่ได้ rerun focused extraction against exact current launcherV2 payloads, จึงใช้เป็นหลักฐานเชิง static/cross-version ที่มีข้อจำกัด provenance ไม่ใช่ runtime verification. ไม่มีการแก้ binary, APK, Worker หรือ database.
- **NEXT:** รอ runs #18 (`50005968498`) / #19 (`50005993968`) ที่ใช้ exporter รุ่นเก่าให้จบก่อน (ห้าม dispatch เพิ่มระหว่างที่ยังทำงาน). ทั้งสอง run ให้ผลเพียงหนึ่ง vtable ต่อ engine และ e161/e173 เป็นคนละ role; หลังจบให้ตรวจ partial outputs แล้ว dispatch workflow หนึ่งครั้งบน commit `2689da3` เพื่อ export manager + per-service vtables ทั้ง 4 ตัว.

### 2026-12-17 — V2 Access Info refresh-task vtable extraction

- **CONFIRMED (static, exact V2 artifact):** run #17 (`49989045605`), artifact `17086847036`, แยก Access Info task เป็นสองชั้นชัดเจน. Manager-level response task: e161 `FUN_02d44970` ใช้ vtable `PTR_FUN_0329cfc8`, ตั้ง response buffer `&DAT_0479627c` ที่ `this+0xe00` และ clear `0x1044` bytes; e173 `FUN_02d6578c` ใช้ `PTR_FUN_032bf120`, ตั้ง `&DAT_047cb67c` ที่ `this+0xe00` และ clear `0x1044` bytes. นี่คือ task ที่รับ response buffer ระดับ manager.
- **CONFIRMED (static, per-service helper):** e161 `FUN_02d8d4ac` ใช้ vtable `PTR_FUN_0329fe30`; e173 `FUN_02dae2c8` ใช้ `PTR_FUN_032c1f88`. ทั้งคู่ใส่ service index, `ticket` จาก per-service buffer (`DAT_047950b8` / `DAT_047ca4b8` + `serviceIndex*0xf00`), และตั้ง task fields `this+0xe00=param_1+1`, `this+0xe08=param_1+0x225` ก่อน enqueue. เป็นคนละ vtable กับ manager-level response task.
- **IMPLEMENTED (analysis tooling only):** `ExportRosHostResultXrefs.java` export 40 slots จากทั้ง manager-level และ per-service vtable ต่อ engine ลง `ros-access-info-vtable-xrefs.tsv` และ decompile targets ลง `ros-access-info-vtable-functions.c`. e161 addresses `0329cfc8` / `0329fe30`; e173 `032bf120` / `032c1f88`; ใช้ address แยกตาม engine ไม่ใช้ address delta. Latest script commit `2689da3`; Tests #306–#309 (`50005700992`, `50005752231`, `50005782681`, `50006368020`) ทั้งหมด `completed/success`.
- **RUN / LIMIT:** Runs #18 (`50005968498`) และ #19 (`50005993968`) ยังทำงานด้วย script รุ่นก่อนบน commit `152c892`: e161 export manager vtable แต่ e173 export per-service vtable จึงเป็น partial/mismatched pair และห้ามใช้เทียบข้าม engine. ยังไม่มี artifact จาก script ใหม่ที่ export ครบทั้ง 4 vtables; response method/schema/endpoint ยังไม่ทราบ.

## 4. สิ่งที่ยังไม่สำเร็จ / ห้ามกล่าวอ้าง

1. ยังไม่ได้พิสูจน์ว่า ROS transaction requests วิ่งไป host ที่ตั้งผ่าน -rosHost.
2. ยังไม่มี ROS service API contract ที่ครบ (base URL, route, HTTP method, headers, auth/token, body, response, errors).
3. ยังไม่ได้ทำ custom ROS service ที่ตอบ transaction requests ได้จริง.
4. ยังไม่ได้พิสูจน์ว่า Online session start / heartbeat / restart / catalog / balance ทำงานกับ server ของผู้ใช้.
5. ยังไม่ได้พิสูจน์ว่า ban notice มีสาเหตุจาก host routing หรือ custom server. ห้าม patch ข้าม ban/privilege enforcement.
6. ห้ามบอกว่าเกม Online สำเร็จเพียงเพราะ launcher login ได้หรือเกมเข้าเมนูได้.

## 5. งานถัดไปตามลำดับ

1. Run #14 และ #15/#16 ไม่ต้องรันซ้ำ; run #17 (`49989045605`) เป็น exact V2 static XREF artifact ที่ตรวจแล้ว. Runs #18/#19 ยังเป็น exporter รุ่นก่อนและกำลังทำงาน; รอให้จบ แล้ว dispatch workflow ใหม่เพียงครั้งเดียวบน commit `2689da3` เพื่อ export vtables ครบทั้ง manager/per-service ของ e161/e173. ตรวจ Worker/RPC แบบอ่านอย่างเดียวแล้ว: ยืนยันเฉพาะ GWSC routes ไม่ใช่ ROS transaction contract.
2. ขอหรือใช้ contract ของบริการ ROS custom ที่ได้รับอนุญาต: base URL, route, method, รูปแบบ request/response, error และข้อกำหนด authentication โดยไม่ส่ง token/secret จริง. หากมี runtime log ให้ใช้เฉพาะข้อมูลที่ลบความลับแล้ว.
3. เมื่อมี contract ที่ตรวจสอบได้ ค่อยเทียบกับขอบเขต GWSC/ROS ที่ยืนยันแล้ว และพิจารณาว่าจำเป็นต้องแยก config `GWSC_API_HOST` / `ROS_SERVICE_HOST` หรือไม่. อย่า deploy route ที่เดาจากชื่อ symbol.
4. ทดสอบกับบริการ custom ที่ได้รับอนุญาตทีละระดับ โดยบันทึกเฉพาะสถานะ/เส้นทางที่ไม่เปิดเผยความลับ; อย่าแก้หรือข้าม ban/privilege enforcement และอย่าอ้างว่า Online สำเร็จจนกว่าจะมีผลทดสอบจริง.

## 6. แหล่งหลักฐานและลิงก์

- Native investigation notes: [docs/NATIVE-ROS-INVESTIGATION.md](NATIVE-ROS-INVESTIGATION.md)
- Latest completed XREF artifact run #14: https://github.com/Freed1680/APKde/actions/runs/49838949576
- XREF writer export runs #15/#16 (older TSV escaping, inspect only as provisional): https://github.com/Freed1680/APKde/actions/runs/49870101025 and https://github.com/Freed1680/APKde/actions/runs/49870205389
- Corrected exporter commit: https://github.com/Freed1680/APKde/commit/f90e9371c9e80e89f0de947a7cc92120d79d5a16
- Targeted ROS pseudocode extraction run #9 (artifact `17033737152`, completed/success): https://github.com/Freed1680/APKde/actions/runs/49870364400
- Previous XREF artifact run #13: https://github.com/Freed1680/APKde/actions/runs/49828491971
- V2 Access Info refresh-task vtable export run #18 (queued): https://github.com/Freed1680/APKde/actions/runs/50005968498
- Duplicate V2 Access Info vtable export run #19 (in progress): https://github.com/Freed1680/APKde/actions/runs/50005993968
- V2 vtable exporter commits: https://github.com/Freed1680/APKde/commit/c5d3e87b04a3da66b384c79df2d4fb0252fd4f67, https://github.com/Freed1680/APKde/commit/6e3252fb82978195b99858ea71087a87c54a75ac, https://github.com/Freed1680/APKde/commit/6a518027cc30fc89862b221d88aa2033d52dbdaf
- Source repo: https://github.com/Freed1680/APKde
- Related Worker repo: https://github.com/Xddx1680/gwsc
- Older option parser artifact run #12: https://github.com/Freed1680/APKde/actions/runs/49827616143

**เมื่อ AI ตัวใหม่เข้ามารับช่วง:** ให้เริ่มจากส่วนนี้และงานข้อ 1 ในหัวข้อ 5 เท่านั้น อย่าเริ่ม reverse engineer ใหม่ตั้งแต่ต้น และอย่าแก้ HANDOFF.txt หลักเพื่อบันทึกความคืบหน้าของงาน ROS นี้ เว้นแต่เป็นการเพิ่ม cross-reference สั้น ๆ ที่จำเป็นจริง ๆ.


### 2026-12-17 — Launcher credential task vtable identified

- **CONFIRMED (static, corrected V2 artifact):** Run #20 (`50008735335`), artifact `17095061704`, shows that the `0xa58`-byte task created by the `GTAV_LAUNCH_EMAIL` / `GTAV_LAUNCH_TOKEN` consumer switches from its initial base vtable (`PTR_FUN_0329c2f0` e161 / `PTR_FUN_032be448` e173) to a dedicated task vtable before copying the credentials and enqueueing. Dedicated vtable: e161 `PTR_FUN_0329cdf8`; e173 `PTR_FUN_032bef50`.
- **INTERPRETATION:** This is a third task class, separate from manager-level Access Info response and per-service refresh tasks. It gives a precise callback-table anchor for tracing how the native launcher credential is processed.
- **NOT YET PROVEN:** No direct data-flow edge yet connects this task to per-service ticket buffers `DAT_047950b8` / `DAT_047ca4b8` or to the response parser that populates the Access Info record. No Worker/API changes are justified from this alone.
- **TOOLING / RESULT:** APKde exporter commit `ba33f7a` added the `launch_credential_task` table. Run #21 (`50011216058`) completed successfully; artifact `17095812961` contains all 40 slots for manager, per-service refresh, and launch-credential task vtables in both e161/e173. Launch-task slot 24 resolves to e161 `FUN_02d848a8` / e173 `FUN_02da56c4`. Each helper builds a separate `rlHttpTask` (`0xe90` bytes), copies a request-template buffer returned by virtual slot 12 into its body area at `+0xe00`, stores callback context at `+0xe80/+0xe88`, sets service index/version, derives host/URL through virtual accessors, configures the request, then queues it through the native HTTP dispatcher. This is a concrete native HTTP request-construction path, but does not establish that the copied template contains `GTAV_LAUNCH_TOKEN` or that it writes `DAT_047950b8` / `DAT_047ca4b8`.
- **IMPLEMENTED (analysis tooling):** APKde commit `972e08c` changes `ExportRosHostResultXrefs.java` to attempt function creation/decompilation only for missing `launch_credential_task` vtable pointers located in executable memory; data/RTTI pointers are never converted. Run #22 (`50091835209`) completed successfully and uploaded artifact `17134696441`; see the CreateTicketSc3 section below. Tests Run #311 (`50091790591`) completed successfully on commit `972e08c`.
- **SUPERSEDED:** Run #22 is complete. See the CreateTicketSc3 credential-flow findings below; the current next action is Run #23 response-helper extraction. Do not change GWSC Worker/Supabase until the response-to-service-ticket writer and ROS wire contract are proven.

### 2026-12-17 — CreateTicketSc3 credential flow recovered

- **CONFIRMED (static, both V2 engines; Run #22 `50091835209`, artifact `17134696441`):** launch credential task callback copies launcher task email from `+0xde` to a 0x310-byte request task at `+0xa8`, and launch token from `+0x755` to request task `+0x10d` (up to 0x200 bytes). The serializer reads these copied fields and emits `email` and `launchToken`; this is a positive data-flow link from the native `GTAV_LAUNCH_TOKEN` consumer into the HTTP request.
- **CONFIRMED (static, e161/e173):** vtable slot 25 returns operation component `auth.asmx/CreateTicketSc3` (`FUN_02dcce14` e161 / `FUN_02deeba8` e173). Slot 26 serializer (`FUN_02d85a1c` / `FUN_02da6838`) emits `ticket` from the per-service buffer (`DAT_047950b8` / `DAT_047ca4b8` + serviceIndex*0xf00), `platformName=pcros`, empty `nickname`, `launchToken`, `fuzzyBuild`, and `email`. LaunchToken and existing service ticket are separate fields; do not treat them as interchangeable.
- CONFIRMED (static response handler and object source; Run #23 50095633921, artifact 17137365256, clarified by Run #28): launch-credential vtable slot 4 (FUN_02d84f64 e161 / FUN_02da5d80 e173) copies task email from +0xde and a string from +0x956 into separate scratch buffers, validates email, then calls the response helper with param_1 + 0x16 (task byte offset +0xb0). Run #28 shows +0x956 is populated by the nested CreateScAuthToken task's slot-19 handler with the extracted response property Result; it is not raw response text. The helper separately copies 0x42a bytes from the embedded CreateTicketSc3 response object at +0xb0 into the base ticket buffer (DAT_047950b8 / DAT_047ca4b8) and copies metadata at +0x430 / +0x438 to companion globals. Individual CreateTicketSc3 wire fields and service-index propagation remain unresolved.
- **IMPLEMENTED / RESULT:** exporter commit `e496e43` added the response helpers and slot-4 callbacks; Run #23 completed successfully with artifact `17137365256`. Full analysis is in `docs/NATIVE-ROS-INVESTIGATION.md` §14.
- **NEXT:** trace the HTTP/RSON deserializer that populates the embedded task response object at `+0xb0`, determine service-index propagation beyond the base buffer, and recover the complete URL/method/response schema. No GWSC Worker, Supabase, V-Clean client or APK changes until this is proven.
- RUN #24 COMPLETE / REQUEST HELPERS CLASSIFIED: Run #24 50105229838, artifact 17140493030, exporter commit 7629fb7, succeeded. e161 FUN_02d795c4 configures HTTP method/request data/headers; e173 FUN_02da8324 selects ROS host/URL and constructs URL-related state. Neither is the response parser. Reinspection of slot-4 callback in Run #23 artifact 17137365256 shows it creates a subordinate 0xe10-byte rlHttpTask, adds ticket, audience=Game, ttlminutes (formatted from 0xa8c0), and empty userdata, then points the child task's output buffer at parent task +0x956 (capacity 0x100). Run #28 proves the child slot-19 handler writes the parsed response property Result there, not the raw HTTP body. Subordinate task vtables: e161 primary 0329d2d8, secondary 0329d0b0; e173 primary 032bf430, secondary 032bf208. Exact conditional ticket source and parser for the separate parent embedded object +0xb0 remain unresolved.
- **RUN #25 COMPLETE (2026-12-18):** APKde main, exporter commit 8602437, Run #25 (50132666536) completed/success; artifact GhidraOptionXrefs id 17154225320. The subordinate HTTP-base slot 12 is e161 FUN_02d8bb80 / e173 FUN_02dac99c: each accepts netHttpRequest, reads/derives HTTP status from request +0x500, applies status/redirect/cache policy, and returns accept/reject. The host-filter slot is e161 FUN_02d8bf4c / e173 FUN_02dacd68, which wildcard-checks URL text against configured host patterns. Primary slot 29 (FUN_02dd152c / FUN_02df32c0) is teardown/destruction. These are HTTP policy/lifecycle methods, not the parser for the separate embedded CreateTicketSc3 object at +0xb0; the CreateScAuthToken Result string at +0x956 is a distinct child-task output. See docs/NATIVE-ROS-INVESTIGATION.md §14.7.
- **RUN #26 COMPLETE:** `50135826257` succeeded, artifact `17155681965`; Tests #315 passed. e161 `FUN_02d6eda4` / e173 `FUN_02d8fbc0` register tasks in ID/status/queue maps after validation; they do not parse response bodies. Parent `+0xb0` producer remains unknown. Next trace registered-task consumers and virtual update/completion dispatch. No backend or client changes; no live ROS claim.
- RUN #28 COMPLETE: exporter commit 03fd770; targeted export Run 50143337385 completed/success and published artifact 17159116136 (334.9 KB). Regression Tests Run #317 (50143328465) passed. Recovered executable targets in both nested HTTP-task vtables; detailed slot 18/19/26 findings and the +0x956 correction are in docs/NATIVE-ROS-INVESTIGATION.md §14.11.
- **RUN #27 COMPLETE:** `50140941984` completed/success; artifact `17156281988`, Tests #316 passed. Artifact contains 22 files; search for `TaskUpdate`, `TaskComplete`, `TaskProcess` returned no matches. Dispatcher references remain present; no response parser proven. Next inspect actual task vtable completion targets rather than relying on symbol names. No backend/client changes.
- **EXPORT FOLLOW-UP:** commit `08e59839` adds named task/HTTP update/completion/process candidates to Ghidra exporter. Run #27 `50140941984` dispatched using cache source `49700042302`. Existing artifact contains dispatcher insertion but no `m_MapNodeByTaskId` consumer; inspect new export, verify candidate semantics before concluding. See §14.10.

- RUN #28 COMPLETE (2026-12-18): APKde main exporter commit 03fd770; Run 50143337385 completed/success and published GhidraOptionXrefs artifact 17159116136 (334.9 KB). Regression Tests #317 (50143328465) passed. Recovered executable targets in both nested HTTP-task vtables.
- RUN #28 RESPONSE FINDING / CORRECTION: e161 slot 19 FUN_02d93740 and e173 slot 19 FUN_02db455c search the decoded response-property list at param_3+0x30 for Result; when valid and shorter than the 256-byte destination, they copy the value to the configured output pointer and return success. The child task configures that pointer to parent +0x956. Therefore +0x956 is the nested CreateScAuthToken Result string, not raw HTTP response bytes. Slot 18 yields auth.asmx/CreateScAuthToken or socialclub.asmx/CreateScAuthToken; slot 26 yields launcherservices or gameservices. These are URL components only, not a complete route or method. See APKde docs/NATIVE-ROS-INVESTIGATION.md §14.11.
- SEPARATE RESPONSE PATH: the parent CreateTicketSc3 object at +0xb0 remains independent. Its generic deserializer/wire-field mapping and service-index propagation are still unknown. Previous references to raw response bytes at +0x956 are superseded. No Worker, Supabase, V-Clean client, or APK changes were made; no live ROS success is claimed.

- **RUN #28 GENERIC RESPONSE DISPATCH:** both engines' shared HTTP-task vtable slot 15 (e161 FUN_02d83ddc; e173 FUN_02da4bf8) appends response text to datGrowBuffer and parses a memory-backed property tree. It reads Status and Error metadata (Code, CodeEx, Context, Location, Msg); Status==1 dispatches to vtable +0x98/slot19, otherwise +0xa0/slot20. Nested CreateScAuthToken slot19 extracts Result; slot20 sets failure -1. This confirms the generic child-response parser and how it feeds parent +0x956. It does NOT prove the outer +0xb0 parser. Details in docs/NATIVE-ROS-INVESTIGATION.md §14.12.
- **OUTER REQUEST ENVELOPE:** launch-credential task slot25 returns auth.asmx/CreateTicketSc3 for both e161/e173. Slot26 serializes ticket (service-indexed stored ticket or empty), platformName=pcros, nickname empty, launchToken from task +0x10d, fuzzyBuild (conditional), and email from +0xa8. ticket and launchToken are distinct request fields. This is outbound mapping only; CreateTicketSc3 response wire fields at +0xb0 remain unknown.

- **NEXT TARGET / EXPORTER UPDATED:** slot24 creates a separate outer HTTP task for CreateTicketSc3 with primary vptr e161 `0329cd10` / e173 `032bee68`, secondary HTTP-base `0329d0b0` / `032bf208`, size `0xe90`; its `+0xe80/+0xe88` fields are populated from slot24 args. Exporter commit `0042d8f` adds this primary table as `launch_credential_http_request_task` (executable-only function recovery). Inspect its response slots next; do not infer the +0xe80/+0xe88 semantic or outer +0xb0 parser yet.
- **REGRESSION TESTS:** APKde Tests #318 (`50148053602`) and manual Tests #319 (`50148150715`) passed for the previous exporter. After adding outer response helpers, push Tests #320 (`50221588484`) and manual Tests #321 (`50221608250`) both passed on commit `5f6d27b`. Outer vtable Ghidra Run #29 (`50148170617`) completed successfully and published artifact `17160675883`; follow-up Ghidra Run #30 (`50221621311`) also completed successfully with artifact `17194001251`.

- **RUN #29 COMPLETE / OUTER RESPONSE HANDLER FOUND:** artifact `17160675883` (336.3 KB), Run `50148170617` success. Outer primary vtable e161 `0329cd10` / e173 `032bee68`: slot18 returns `task+0xe00` response buffer; slot19 is the success parser/consumer chain (e161 `02d81088 -> 02d81b00 -> 02d815d0`; e173 `02da1ea4 -> 02da291c -> 02da23ec`), passing `task+0xe80` into the final stage; slot20 sets failure status `-1`. Thus outer response handler is identified, but exact wire keys/object layout and `+0xe80/+0xe88` pointee semantics remain unproven. See NATIVE-ROS-INVESTIGATION.md §14.14.
- **SUPERSEDED:** outer CreateTicketSc3 response helper export is complete; see Run #30 and Run #31 below.

- **RUN #30 COMPLETE / RESPONSE FIELD MAPPING:** APKde Ghidra Run #30 (`50221621311`) succeeded on commit `5f6d27b`; artifact `17194001251`. The outer `CreateTicketSc3` response parser finds `Result` and confirms required fields `Ticket`, `SecsUntilExpiration`, `PlayerAccountId`, and `SessionKey`. It also consumes `Region`, `Privileges`, `SslServices`, `DisabledSecurityFlags`, `SessionId`, `SessionTicket`, `CloudKey`, `PublicIp`, `PosixTime`, and `IsSubAccount`; several are optional. e161/e173 show matching names. See `docs/NATIVE-ROS-INVESTIGATION.md` §14.15 for offsets and caveats.
- **CONSTRUCTOR CONTEXT (CORRECTED BY RUN #31):** outer slot24 copies `param_4`/`param_5` into task `+0xe80/+0xe88`. e161 passes `&DAT_047957c0` / `&DAT_04795e00`; e173 passes `&DAT_047cabc0` / `&DAT_047cb200`. `+0xe80` is the persistent parsed-response state target. `+0xe88` is directly read by shared HTTP slot15 as a `datGrowBuffer*` used to append incoming response text. The decompiler renders the read as `param_1[0x1d1]` (`0x1d1*8=0xe88`), which is why the earlier literal-offset search missed it. See APKde §14.17.
- **RUN #31 COMPLETE:** Ghidra export Run #31 (`50225524080`) succeeded on commit `7d6a62b`; artifact `17195920548` (358.4 KB). All six delegated helpers decompiled successfully for e161/e173. It identifies `Privs`, `Services`, and `RockstarAccount` nested structures; details in APKde `docs/NATIVE-ROS-INVESTIGATION.md` §14.16.

- **TEST STATUS:** APKde push Tests #322 (`50223883528`) and manual Tests #323 (`50225375453`) both passed before Ghidra Run #31. No runtime/backend code changed.

- **RUN #31 RESPONSE SUB-SCHEMA:** `Privs` is an optional collection of records with `id` (0–27), `g` (grant boolean/0/1), and optional `ed` (unsigned 64-bit). `Services` optionally contains integer `Count` and per-entry strings `ep` and `h` (up to 32 entries). e161 outer CreateTicketSc3 HTTP task slot13 `FUN_02d84758` / e173 `FUN_02da5574` wildcard-match candidate text against `ep` (record +0x40) and return `h` (record start) as selected host; on no match they fall back to configured `-rosHost` or built-in default. The same routing code also appears in manager-access-info slot13 `FUN_02d8c014` / `FUN_02dace30`. This proves the table directly participates in outer CreateTicketSc3 host selection: `ep` is a match pattern and `h` the host output, not a direct numeric service-index map. `RockstarAccount` is optional, but if present requires a valid signed 64-bit `RockstarId`; optional children include `Age`, `AvatarUrl`, `CountryCode`, `Email`, `LanguageCode`, `Nickname`, and `ZipCode`. e161/e173 agree. **Correction:** shared HTTP slot15 e161 `FUN_02d83ddc` / e173 `FUN_02da4bf8` reads task `+0xe88` as `datGrowBuffer*`, calls `Preallocate`, and copies incoming response text into it. It then parses the supplied response text for `Status` and `Error` (`Code`, `CodeEx`, `Context`, `Location`, `Msg`) and dispatches success/failure. The buffer pointer is `param_5`, exactly +0x640 from the `param_4` persistent state base (`DAT_04795e00 = DAT_047957c0 + 0x640`; `DAT_047cb200 = DAT_047cabc0 + 0x640`). The same backing object has a separate observer list at relative +0x48; this adjacent list is not the direct response-buffer role of `+0xe88`. The earlier 'no read' conclusion was wrong because pseudocode used `param_1[0x1d1]` instead of literal `+0xe88`. See APKde §14.17.
- **NEXT:** trace the lifetime and later readers of the `datGrowBuffer` at `+0xe88`, then map generated `Services.ep` match identities to transaction service indices/task selection. Do not build endpoint/schema assumptions into Worker/Supabase before that evidence exists.

- **RUN #31 LIFECYCLE FOLLOW-UP:** outer HTTP task slots 29/30 alias launch-credential teardown functions; slots 32/33 alias launch-credential update/control functions (including the nested CreateScAuthToken task flow). These inherited lifecycle methods do not read `+0xe88`; the direct reader is shared HTTP slot15 as detailed above. The pointer target also contains an intrusive observer-list structure at relative `+0x48`, registered and dispatched by the Access Info manager. For Services routing, slot14 creates a four-component candidate; its category component is `launcherservices` or `gameservices`, then slot13 wildcard-matches it against `Services.ep` and chooses `h`. More detail in APKde `docs/NATIVE-ROS-INVESTIGATION.md` §14.17.

- **OBSERVER CALLBACK EXPORT EXTENSION:** APKde commit `54f0b03` extends the Ghidra export with XREF owners for observer-list head/tail/count and registered nodes in both engines, plus callback candidates e161 `FUN_02d8d89c` / `FUN_02dbc374` and e173 `FUN_02dde108`. Push Tests #324 (`50229153975`) and manual Tests #325 (`50229460881`) both passed. Ghidra Run #32 (`50229587880`) was dispatched on `main` to inspect observer callbacks and remaining response-buffer readers. No runtime/backend edits.


### 2026-12-18 — preliminary observer callback note (superseded)

The initial Run #31 inspection established that the observer dispatcher passes `&local_c0` in its callback calls, but did not distinguish its one-argument and two-argument dispatch forms. That simplified description is superseded by the Run #32 callback-body analysis immediately below. Use the per-callback call signatures and behaviors in the Run #32 section as the current evidence.


### 2026-12-18 — Run #32 observer callback bodies recovered

- **CONFIRMED:** Ghidra Run #32 (`50229587880`) completed/success on APKde `main` commit `14533fc`; artifact `GhidraOptionXrefs` id `17197300960` (390.4 KB). The exporter decompiled e161 `FUN_02d8d89c`, e161 `FUN_02dbc374`, and e173 `FUN_02dde108` successfully.
- **CALL SHAPE CORRECTION:** observer dispatcher e161 `FUN_027ae1c8` / e173 `FUN_027cc2e0` has two forms: a zero-first-word node calls its function pointer at `+8` with one argument `&local_c0`; a tagged/indirect node resolves a target and calls `(plVar39, &local_c0)`. Therefore the earlier simplified statement that every callback receives only `&local_c0` is superseded.
- **CONFIRMED — e161 `FUN_02d8d89c` (two args):** checks virtual state from second argument plus context flags in first argument. Depending on `DAT_04795338`, it resets context state/delay or invokes `FUN_02d8d4ac` in the branch where the refresh context is not already state 1. It is an Access Info state/request-control callback, not the CreateTicketSc3 response parser.
- **CONFIRMED — e161 `FUN_02d8d4ac`:** the helper called by the callback is the known per-service refresh-task constructor: creates a `0xe10` `rlHttpTask`, writes service index at task `+0xdf0`, serializes `ticket` from `DAT_047950b8 + serviceIndex*0xf00` (or empty string under its non-valid branch), sets callback/state context at `+0xe00/+0xe08`, and queues through `FUN_02d6eda4`. The callback's decompiled call does not expose an explicit argument, so exact service-index propagation through this path is still UNKNOWN.
- **CONFIRMED — one-arg cache-clear callbacks:** e161 `FUN_02dbc374` and e173 `FUN_02dde108` call a virtual state method; when it returns zero, they lock a mutex and zero an indexed buffer range. e161 globals: `DAT_047aff08`, `DAT_047aff10`, mutex `DAT_047b0098`; e173 globals: `DAT_047e5308`, `DAT_047e5310`, mutex `DAT_047e5498`. Exact cache semantics are UNKNOWN. Neither body directly reads task `+0xe88`.
- **UNKNOWN:** Run #32 did not export an e173 two-argument equivalent for e161 `FUN_02d8d89c`; do not assume the implementations are identical. None of the three callback bodies directly reads the outer response `datGrowBuffer*`, but other response completion/lifetime readers remain to be checked.
- **NEXT:** identify any e173 counterpart, determine the first argument/context and service-index flow into `FUN_02d8d4ac`, complete XREF/lifetime analysis for outer task `+0xe88`, and map `Services.ep` identities to transaction service indices/task selection. No wire-format or endpoint claim; no Worker/Supabase/client/APK/native-runtime changes.


### 2026-12-18 — manager `Services.ep` identity recovered (Run #33)

- **CONFIRMED (Run #33 artifact `17199157148`, 390.5 KB):** manager Access Info slot18 returns the same literal `presence.asmx/GetPresenceServers` in e161 `FUN_02d8697c` and e173 `FUN_02da7798`.
- **CANDIDATE SHAPE:** shared slot14 builder formats `%s/%d/%s/%s` from config base, config `+0x10`, slot26 category (`launcherservices` if task `+0xdf4==1`, else `gameservices`), and slot18 operation `presence.asmx/GetPresenceServers`. Manager slot13 wildcard-matches this candidate against `Services.ep` and selects host `h` on match.
- **LIMIT:** base value, integer value, runtime category branch and actual matching `ep` are unknown. This is a manager Access Info candidate, not a complete URL and not proof of a per-service transaction route or numeric service-index mapping.
- **ROLE:** do not confuse manager slot18 with outer CreateTicketSc3 HTTP task slot18 (returns `task+0xe00`).
- **TEST / PROVENANCE:** manager slot18 recovery was added in APKde commit `9d758a1`; Tests #326 (`50234371147`) passed; Run #33 (`50234453175`) completed/success and produced artifact `17199157148`.
- **NEXT:** inspect per-service refresh-task slots13/18 from the targeted exporter added in APKde commit `02d9125`, and continue response-buffer ownership tracing. No Worker/Supabase/client/APK/native runtime changes.


### 2026-12-18 — manager Access Info refresh index confirmed

- **CONFIRMED (Run #32 artifact `17197300960`):** e161 `GameTransactionSessionMgr::InitManager` (`027b0a78`) sets `DAT_047972f8=0` then calls `FUN_02d8d4ac(&DAT_047972f8)`; e173 `InitManager` (`027ceb90`) sets `DAT_047cc6f8=0` then calls `FUN_02dae2c8(&DAT_047cc6f8)`. Both helpers read `*param_1` into refresh task `+0xdf0`, so this manager-initialization path is confirmed to request native service index `0` in both builds.
- The `ticket` request field comes from `DAT_047950b8 + index*0xf00` (e161) / `DAT_047ca4b8 + index*0xf00` (e173); for this call site index 0, it selects each array's base entry.
- **LIMIT:** the semantic name of index 0 and its relationship to `Services.ep` patterns remain unknown. This is not a mapping for every other transaction task/service index. Do not treat `InitManager(int)`'s own argument as the service index; the shown function returns early for nonzero argument.
- **NEXT:** inspect Run #33 manager slot18 body, then trace separate per-service vtable slot13/slot18 and non-manager transaction index sources. No endpoint/method/encoding claim and no backend/client/native-runtime changes.


### 2026-12-18 — per-service Access Info response handler recovered (Run #32)

- **CONFIRMED (both V2 engines; artifact `17197300960`):** per-service refresh-task success handler is e161 slot19 `FUN_02d8cee8` / e173 slot19 `FUN_02dadd04`. It is separate from outer CreateTicketSc3 slot19.
- **HTTP envelope:** shared slot15 parses top-level `Status` and `Error` (`Code`, `CodeEx`, `Context`, `Location`, `Msg`); `Status==1` dispatches parsed property-tree root into per-service slot19. Otherwise slot20 failure path runs.
- **`Route.assignedServer` fields:** `port` integer → Access Info record `+0x84`; `id` integer → `+0x80`; `url` value → record base (copy capped at 127 bytes plus terminator); `serviceAccessToken` value → `+0x88` (length must be `<0x801`, max 2048 bytes). Success also requires non-empty URL and token buffers. The handler calls e161 `FUN_02d58f58` / e173 `FUN_02d79d74` to process/copy part of the assignedServer subtree into record `+0x88c`; detailed structure meaning unknown. No additional port/id range validation is visible beyond integer parse.
- **Delay response branch:** recognizes `Delay.reason` and integer `delaySeconds`. Case-sensitive reason values: `NO_SERVER_AVAILABLE` → result code 2/return false; `GEO_MOVE` → store delaySeconds through task `+0xe08`, code 1/return true; `NO_SERVERS_INGRESS` → code 3/return false. Unknown/malformed cases return failure (`*param_4=-1`, return 0). Higher-level retry semantics remain unproven.


- **RUN #33 MANAGER OPERATION:** e161 manager slot18 `FUN_02d8697c` and e173 `FUN_02da7798` both return `presence.asmx/GetPresenceServers`. Together with the shared `%s/%d/%s/%s` builder and category slot26, this fixes the manager candidate form as `%s/%d/<launcherservices|gameservices>/presence.asmx/GetPresenceServers` before `Services.ep` wildcard matching. Config base/integer and actual `ep` value remain unknown; this is not the per-service refresh route. Artifact `17199157148`, APKde Run #33 `50234453175`. See APKde `docs/NATIVE-ROS-INVESTIGATION.md` §§14.19, 14.22.
- **PARITY / LIMIT:** e161/e173 field names and behavior match. Property-tree parser evidence does not prove JSON/XML or complete namespace/casing behavior. This is distinct from CreateTicketSc3's `Result` response. No full endpoint, HTTP method, or request serialization recovered yet.
- **NEXT:** resolve manager slot18 and per-service slots13/18 in pending Ghidra runs; map `Services.ep` identity plus nonzero service indices; finish `+0xe88` ownership. No Worker/Supabase/client/APK/native runtime changes or Custom Server route implementation yet.


### 2026-12-18 — focused Run #34 dispatched

- **TEST:** APKde Tests #328 (`50235508139`) passed on commit `8e2ed19`.
- **TOOLING:** commit `8e2ed19` adds XREF target globals for persistent CreateTicketSc3/response backing objects (e161 `047957c0` / `04795e00`; e173 `047cabc0` / `047cb200`) and helper exports for e161 `FUN_02d58f58` / e173 `FUN_02d79d74`, which process the per-service `assignedServer` subtree.
- **RUN:** Ghidra Run #34 (`50235787665`) completed/success on APKde `main` commit `3215935`; artifact `GhidraOptionXrefs` id `17200645370` (391.9 KB). It decompiled per-service slot13/18 in both engines and exported assigned-server subtree helpers and persistent state/buffer XREFs.
- **RESULT:** see the per-service `Conductor.asmx/Route` candidate, `Services.ep` → host-map copy flow, fallback host and URL template in the Run #34 section below. The XREF list does not yet settle response-buffer allocation/ownership lifetime.


### 2026-12-18 — per-service refresh request configuration (partial)

- **CONFIRMED (Run #33 artifact `17199157148`, e161):** per-service refresh constructor `FUN_02d8d4ac` passes config tuple `local_50=1`, `local_4c=2`, `local_48=0` to helper `FUN_02d795c4`, then separately adds body field `ticket` from its service-indexed ticket buffer.
- **CONFIRMED:** e161 `FUN_02d795c4` passes method selector `2` to `FUN_02cfbdb0`; the tuple's byte `1` causes it to add `Content-Type: application/x-www-form-urlencoded; charset=utf-8` unless already set.
- **LIMIT:** `FUN_02cfbdb0` is not yet decompiled, so selector `2` is not mapped to POST/PUT/etc. The complete request body/encoding remains unknown.
- **CROSS-ENGINE:** e173 constructor `FUN_02dae2c8` passes the same config tuple to `FUN_02d9a3e0` and then adds its `ticket` field, but the e173 helper body is not in Run #33. Its actual method/header mapping remains unverified.
- **NEXT:** export e161 `FUN_02cfbdb0` and e173 `FUN_02d9a3e0`; resolve per-service task slots13/18 via Run #34. Do not label this request POST or implement a server endpoint yet.


### 2026-12-18 — request method selector helpers recovered (Run #35)

- **TOOLING:** APKde commit `aa59ece` added hints for e161 `FUN_02cfbdb0` and e173 `FUN_02d9a3e0`; Tests #329 (`50236229506`) passed.
- **RUN #35:** completed/success on snapshot `6270bb3`, artifact `17199913527` (393.1 KB).
- **CONFIRMED:** e161 `FUN_02cfbdb0` stores its selector at `netHttpRequest +0x4fc`; per-service constructor supplies selector `2`; it then configures/schedules the request via `FUN_02d012f8` (not yet decompiled). e173 `FUN_02d9a3e0` accepts selector values 1–3, passes selector `2` to `FUN_02d1cbcc` for this task, and conditionally adds `Content-Type: application/x-www-form-urlencoded; charset=utf-8`; it stores the optional request-data pointer into task state.
- **METHOD TABLE CLUE:** HTTP-base slot12 e161 `FUN_02d8bb80` / e173 `FUN_02dac99c` indexes string-pointer tables `DAT_0338bfd8` / `DAT_033ae918` with `netHttpRequest +0x4fc` and incorporates the pointed-to string into request-associated digest/validation material. Table text not yet exported, so selector `2` is not mapped to GET/POST/PUT.
- **LIMIT:** Run #35 snapshot predates the serializer and method-table export commits; no literal verb, body encoding or form escaping proven.


### 2026-12-18 — Access Info URL assembler recovered (Run #33)

- **CONFIRMED:** e161 `FUN_02d78de4` / e173 `FUN_02d99c00` are shared slot16 URL assemblers for manager and per-service Access Info task vtables. They call slot13 to obtain host, slot14 to obtain path, and slot11 for scheme choice (`https://` if nonzero, `http://` if zero), then format `%s%s/%s`.
- **MANAGER URL TEMPLATE:** manager slot13 chooses `h` through `Services.ep`; slot14 formats `%s/%d/%s/%s` from the `rlTitleId` string-compatible base field, integer at `rlTitleId +0x10`, slot26 category (`launcherservices`/`gameservices`), and slot18 `presence.asmx/GetPresenceServers`. URL template: `https://{h}/{rlTitleId base field}/{rlTitleId +0x10}/{category}/presence.asmx/GetPresenceServers` or `http://` depending on slot11. e161 `rlInit` `FUN_02d43ac4` / e173 `FUN_02d648e0` copy `0x250` bytes from typed `rlTitleId *param_3` to static storage; actual values/field semantics remain unknown.
- **PER-SERVICE (resolved in Run #34):** the task shares slot14/16 but its distinct slot13/18 are now decompiled: slot18 e161 `FUN_02dce96c` / e173 `FUN_02df0700` returns `Conductor.asmx/Route`; slot13 e161 `FUN_02dce7c8` / e173 `FUN_02df055c` selects host by wildcard-matching the generated path against the Services host map, with `conductor-{domain}.ros.rockstargames.com` fallback. The Services table is copied by outer CreateTicketSc3 consumers into e161 `DAT_04797bb8`/count `DAT_047afe18`, e173 `DAT_047ccfb8`/count `DAT_047e5218`, max 32 records, stride `0x140`, `ep` at `+0x40`, `h` at base. This proves the CreateTicketSc3 Services records feed per-service host selection. Per-service slot14 path is `{rlTitleId base field}/{rlTitleId +0x10}/{launcherservices|gameservices}/Conductor.asmx/Route`; shared slot16 adds `https://` or `http://` and the selected host. The actual `rlTitleId` field values remain unknown. See APKde `docs/NATIVE-ROS-INVESTIGATION.md` §§14.27, 14.29.
- **LIMIT / NEXT:** this is a dynamic URL template, not a resolved literal endpoint. Config prefix/integer, category and matched host remain runtime-dependent. Finish method-selector mapping, full request serialization and `+0xe88` ownership before server implementation.

- **URL PREFIX PROVENANCE (Run #34 cross-check):** `rlInit` in e161 `FUN_02d43ac4` / e173 `FUN_02d648e0` is typed as `rage::rlInit(..., rlTitleId*, ...)` and copies `0x250` bytes from `param_3` into static objects at `DAT_0479220a` / `DAT_047c760a`. Slot14 passes the object base to `%s` and reads `+0x10` as `%d`. The first field's meaning/string and the integer value are not decoded; do not substitute a guessed title id or number.


- **RUN #35 REQUEST METHOD FOLLOW-UP:** APKde Run #35 (`50237059759`) completed/success on snapshot `6270bb3`; artifact `17199913527` (393.1 KB). It recovered e161 selector storage at `netHttpRequest +0x4fc`, e173 request-config selector validation/dispatch, and showed HTTP-base slot12 indexing selector text tables `DAT_0338bfd8` / `DAT_033ae918`. The actual strings and lower-level dispatch were not exported in that artifact, so selector 2 is still not mapped to a literal verb.


### 2026-12-18 — request field append helpers added to exporter

- **CONFIRMED (Run #36 artifact `17200564628`):** per-service field append helpers e161 `FUN_02cfcd00` / e173 `FUN_02d1db1c` build a `"%s%s="` key prefix, append the key through e161 `FUN_02cfcdec` / e173 `FUN_02d1dc08`, then append nonempty value bytes via e161 `FUN_02cfd0b0` / e173 `FUN_02d1decc`; field counter `+0x5dc` increments. Encoding and escaping remain unresolved.
- **TOOLING:** APKde commit `9a3fca3` adds these two per-engine helper names to Ghidra decompilation hints. Tests #330 (`50238049708`) completed/success on this commit.
- **RUN #36 COMPLETE:** Run #36 (`50238676508`) succeeded on snapshot `2e07ced`; artifact `17200564628` (395.9 KB) contains the request setup and field append pseudocode. The selector-table TSVs were generated according to the logs but omitted from the artifact upload, so selector 2's string remains unavailable.


### 2026-12-18 — method table and field serialization export results (Run #36)

- APKde commit `e38d3bf` exports selector tables e161 `DAT_0338bfd8` / e173 `DAT_033ae918` to `ros-http-method-table.tsv`; Tests #331 (`50238536548`) passed.
- APKde commit `2e07ced` forces targeted decompilation of e161 `FUN_02d012f8`, e173 `FUN_02d1cbcc`, and both `ticket` field append helpers. It creates missing functions only for executable-memory targets.
- Tests #332 (`50238643180`) passed on `2e07ced`. Ghidra Run #36 (`50238676508`) completed/success and produced artifact `17200564628` (395.9 KB).
- Both engines decompile field helpers that build a `"%s%s="` prefix, append key and value separately, and increment request field count. e161 `FUN_02d012f8` parses URL scheme/host/optional port/path/query; e173 wrapper `FUN_02d1cbcc` delegates to URL parser `FUN_02d22114`.
- The run log confirms both selector string tables were exported, but artifact `17200564628` omitted their TSV files. Selector 2 remains unmapped; percent-encoding/value escaping, separators and complete form-body layout also remain unproven.


### 2026-12-18 — response-buffer lifecycle exporter added

- APKde commit `f6b403e` adds lifecycle decompilation targets: e161 `FUN_02d511e8` / `FUN_02d52b9c`, e173 `FUN_02d739b8`. The e161 init path registers `LAB_02d511e8` with `__cxa_atexit`, allowing init and cleanup to be inspected together with response-buffer globals.
- Tests #333 (`50239377669`) completed/success on `f6b403e`.
- Run #36 (`50238676508`) completed on earlier snapshot `2e07ced`, so its artifact does not include lifecycle targets from `f6b403e`. The next latest-main Ghidra run will include those init/cleanup targets.
- **LIMIT:** no response-buffer ownership conclusion yet. Outer task `+0xe88` remains a confirmed `datGrowBuffer*`; construction/destruction/reuse/lifetime remain unknown.


### 2026-12-18 — service-scoped Authorization header selection confirmed

- **CONFIRMED (Run #34 artifact `17200645370`):** `GameTransactionBaseHttpTask::ApplyServiceTokenHeader(int)` e161 `027b3928` / e173 `027d1a40` compares its integer argument with the manager's current service index (`DAT_047972f8` / `DAT_047cc6f8`) and requires Access Info state `3` (`DAT_04797ba4` / `DAT_047ccfa4`). The actual record pointer is separate (`DAT_047972fc` / `DAT_047cc6fc`); when that pointer and its token at `+0x88` are nonempty, it adds `Authorization: RSACCESS token={serviceAccessToken}` via e161 `FUN_02cfca04` / e173 `FUN_02d1d820`. If `UsesGSToken` (vtable `+0x110`) is true, it instead reads `GameTransactionSessionMgr::Get()+0xc0` and adds `Authorization: GSTOKEN token={sessionToken}`.
- **CONFIRMED:** `GetUrlHostName` e161 `027b2dd8` / e173 `027d0ef0` reads an integer at task `+0x7c0`, compares it against the manager's current service index, then returns the corresponding Access Info URL/base field when the record is ready. This shows service-scoped index use for both host and Authorization token selection.
- **LIMIT:** no semantic names for nonzero index values are proven; individual task classes can select GSToken by their virtual flag. Do not confuse service index with `netHttpRequest +0x4fc` HTTP-method selector.
- **NEXT:** APKde commit `a0157f6` adds caller XREF export for `ApplyServiceTokenHeader` and `GetUrlHostName` in both engines; Tests #334 (`50239954488`) passed. Inspect `ros-service-index-callers.tsv` and decompiled caller owners in the next Ghidra artifact to map task classes and nonzero service-index propagation. No Worker/Supabase/client/APK/native runtime changes.


### 2026-12-18 — outer response buffer global backing object confirmed

- **CONFIRMED (Run #34 artifact `17200645370`):** e161 outer constructor `FUN_02d848a8` assigns `task+0xe80=param_4`, `task+0xe88=param_5`; manager caller `FUN_02d44970` passes `&DAT_047957c0` and `&DAT_04795e00`. e173 constructor `FUN_02da56c4` does the same; manager caller `FUN_02d6578c` passes `&DAT_047cabc0` and `&DAT_047cb200`.
- **BUFFER TYPE:** shared HTTP slot15 e161 `FUN_02d83ddc` / e173 `FUN_02da4bf8` treats `task+0xe88` as `rage::datGrowBuffer*` and appends HTTP response text. Thus the outer CreateTicketSc3 task's `+0xe88` points to a global/static backing object (`DAT_04795e00` / `DAT_047cb200`), not an inline body string.
- **INIT EVIDENCE:** e161 `_INIT_126` initializes `DAT_047957c0` and grow-buffer object `DAT_04795e00` (including initial capacity/bookkeeping values) and registers `LAB_02d511e8` through `__cxa_atexit`. e173 XREFs confirm `_INIT_126` writes `DAT_047cb200`; the e173 initializer/cleanup counterpart is still to be decompiled.
- **LIFETIME UNKNOWN:** cleanup callback body, exact destruction timing, and whether the grow buffer is reset/reused per request are not yet proven. Do not claim buffer lifecycle complete.
- **RUN #37 STATUS:** Run #37 (`50241133500`) failed and produced no artifact. The likely writer-lifetime cause and corrective commit are documented below; do not use Run #37 as protocol evidence.


### 2026-12-18 — response-buffer append behavior and Run #37 exporter failure

- **CONFIRMED (Run #36 artifact `17200564628`):** e161 `FUN_02d83ddc` and e173 `FUN_02da4bf8` read current used size from `datGrowBuffer +0x0c`, preallocate `current_size + strlen(response_text) + 1`, copy at `buffer_base + current_size`, and update the used size by the copied byte count. If the grow-buffer NUL flag is set, they write a terminator at the new end. Slot15 is append-at-current-size, not overwrite/reset.
- **LIMIT:** slot15 itself does not clear the current size before append. A separate reset may occur before a later request; do not conclude cross-request concatenation until all reset writes to `+0x0c` are traced.
- **RUN #37 FAILURE:** Ghidra Run #37 (`50241133500`) failed in the combined helper export and produced no artifact. Job output did not include the redirected per-engine script log, so the exact exception was not captured.
- **LIKELY SCRIPT DEFECT / FIX:** inspection found `functionWriter` was switched to the service-index caller pseudocode file inside a try-with-resources, then left pointing at that closed writer while later helpers were decompiled. APKde commit `b53ca98` restores the primary writer and resets the decompile-deduplication set after the block. Tests #338 (`50242057821`) passed.
- **FAILURE DIAGNOSTICS / REGRESSION:** commit `7276c5b` prints the last 160 lines of the per-engine Ghidra log on script failure or missing output; Tests #339 (`50242081978`) passed. Commit `898e12b` adds tests for writer restoration and workflow diagnostics; commit `7434e62` adds `tests/**` to the Tests workflow path filter. Tests #340 (`50242246611`) passed, and its `unittest.log` confirms both regression cases ran and passed.
- **RUN #38 COMPLETE:** APKde Ghidra Run #38 (`50242421832`) completed/success on APKde `main` commit `e6185b7`; artifact `17202358213` (421.7 KB). See the Run #38 findings below and APKde `docs/NATIVE-ROS-INVESTIGATION.md` §14.37.
- **LIFETIME LIMIT (updated by Run #38):** e161 now has a confirmed process/module teardown callback for the global response buffer; per-request reset/reuse remains UNKNOWN. e173 initialization is confirmed but its matching cleanup callback body is still unresolved. No Worker/Supabase/client/APK/native runtime changes.

### 2026-12-18 — Run #38 complete: per-service HTTP verb and lifecycle checkpoint

- **PROVENANCE:** APKde Ghidra Run #38 (`50242421832`) succeeded on APKde `main` commit `e6185b7`; artifact `17202358213` (421.7 KB). APKde regression Tests #340 (`50242246611`) passed before dispatch.
- **CONFIRMED — HTTP verb:** both engine method tables map selector `2` to `POST` (`1=GET`, `3=PUT`, `4=DELETE`, `5=HEAD`; `0=INVALID`). Per-service Access Info refresh setup supplies selector `2` in e161/e173, so `Conductor.asmx/Route` uses `POST` in both builds.
- **CORRECTED:** Conductor POST is confirmed, but its request body and Content-Type remain unknown. The form Content-Type / ticket serializer findings belong to launch-auth CreateScAuthToken / CreateTicketSc3, not the per-service Conductor task.
- **CONFIRMED — buffer teardown boundary:** e161 `_INIT_126` registers `LAB_02d511e8` through `__cxa_atexit`; cleanup `FUN_02d511e8` calls `FUN_028a5e80(&DAT_04795e00)`. This is a process/module teardown cleanup path, not evidence of per-request reset. e173 `_INIT_126` initializes corresponding `DAT_047cb200`, but the artifact does not recover a matching cleanup body.
- **SERVICE-INDEX / TOKEN CONSUMER:** Run #39 maps four GameTransactionHttpTask derived vtable owners (HeartBeat, GetCatalog, SessionRestart, GetBalance). GetUrlHostName reads transaction service index from task +0x7c0 and resolves a per-service Access Info hostname. ApplyServiceTokenHeader selects RSACCESS (per-service token) or GSTOKEN (session manager token). Numeric values assigned to +0x7c0 remain unknown; keep them distinct from HTTP method selector +0x4fc.
- **NEXT:** map the vtable/data owners and task Configure/constructor paths; locate request-level buffer reset writes; recover e173 cleanup parity; complete form-field byte transformation. Continue Native Reverse Engineering before any Worker/Supabase/client/APK/native runtime implementation. Technical detail: APKde `docs/NATIVE-ROS-INVESTIGATION.md` §14.37.

### 2026-12-18 — Run #39 dispatched: vtable ownership and lifecycle follow-up

- **TOOLING:** APKde exporter adds `ros-service-index-vtable-context.tsv`, a ±0x80-byte qword window around DATA refs to `ApplyServiceTokenHeader` and `GetUrlHostName`, including resolved symbols and function names. The workflow now requires and uploads one TSV for each engine. e161 lifecycle target `02d53ed0` and e173 targets `02d74cec` / `02d72028` are added as XREF candidate owners; their roles are not assumed.
- **TEST:** APKde Tests #349 (`50248284433`) passed on commit `d0a45c3`. Earlier Tests #341–#348 failed during wiring/old assertion corrections; they are superseded by the successful corrected test run.
- **RUN #39 COMPLETE:** APKde Ghidra Run #39 (50248426331) succeeded; artifact 17204393953 (434.9 KB). It identifies four transaction vtable owners and the per-service Conductor operation/category/host-selection and response-handler bodies. Details are in APKde docs/NATIVE-ROS-INVESTIGATION.md §14.40.
- **NEXT:** recover constructor/factory owners that write transaction service index at +0x7c0; recover the Conductor POST body/content type from its own request path; then trace response-buffer reset/reuse and e173 teardown. Do not use the launch-auth body encoder as a Conductor substitute. No Worker/Supabase/client/APK/native runtime changes.

### 2026-12-18 — Run #39 Conductor response contract correction

- **SLOT26 CORRECTION:** e161 02d8bfe4 / e173 02dace00 returns service category launcherservices when +0xdf4 == 1, otherwise gameservices. It is not a request serializer.
- **SERVICE IDENTITY:** shared per-service slot14 formats %s/%d/%s/%s from manager global string, manager integer at +0x10, category, and slot18 operation Conductor.asmx/Route. Slot13 wildcard-matches this candidate against Services.ep and selects Services.h; no-match fallback is conductor-<domain>.ros.rockstargames.com.
- **RESPONSE SCHEMA (static parser contract):** slot19 reads Route.assignedServer.port, id, url, and Route.serviceAccessToken, then writes URL/id/port/token into Access Info storage (base, +0x80, +0x84, +0x88). It also handles Delay.reason / delaySeconds values NO_SERVER_AVAILABLE, GEO_MOVE, and NO_SERVERS_INGRESS as result codes 2, 1, and 3; malformed/unknown responses fail with -1.
- **INDEX CONSUMER:** transaction GetUrlHostName uses task +0x7c0 to retrieve the corresponding Access Info hostname; ApplyServiceTokenHeader uses either per-service RSACCESS token or session GSTOKEN. Numeric service-index assignment remains unknown.
- **UNKNOWN:** Conductor request body/Content-Type, numeric service-index writes in transaction constructors/factories, per-request buffer reset and e173 cleanup.
- **HOST FALLBACK DISTINCTION:** manager_access_info_task slot13 (`02d8c014` / `02dace30`) uses the same Services.ep -> Services.h wildcard table, but its fallback is the manager `rosHost` option (e161 option key confirmed) or `roscaelifer.thevakhovske.eu.org`; the per-service Conductor task falls back to `conductor-<domain>.ros.rockstargames.com`. Do not merge the two fallback policies.


### 2026-12-18 — Runs #40–#41: transaction vtable reference results

- APKde exporter commit `cffa6bd` adds `ros-service-task-vtable-xrefs.tsv` for six target task tables per engine, recording references and containing-function owners. Commit `7f36070` corrected TSV delimiters. Tests #350 (`50264932585`) and #351 (`50265012896`) passed. Run #40 (`50265421218`) failed before Ghidra due to a doubled line-continuation backslash; commit `52e2ab8` fixed it and Tests #352 passed; Tests #353 exposed an over-broad assertion, corrected in `c6e0ce5`, and Tests #354 passed.
- Ghidra Run #41 (`50266260213`) completed/success on APKde `main` commit `0f3edf4`; artifact `17211829733` (`GhidraOptionXrefs`, 436.9 KB). It resolved the manager Access Info and per-service refresh task custom vtable references. The per-service table confirms Conductor slots 13–19.
- **RUN #41 ADDRESS CORRECTION:** the four old transaction target values were `GetUrlHostName` method-slot cells, not object-facing vptr address points. The zero-reference count at those cells is not evidence that transaction constructors lack references.
- **VERIFIED ABI ADDRESS POINTS:** the RTTI-bearing transaction vtable symbol marks offset-to-top; the RTTI pointer is +8; object-facing vptr is symbol +0x10. e161 address points: HeartBeat `03276ff0`, GetCatalog `03277348`, SessionRestart `032774a8`, GetBalance `03277608`. e173: `03299148`, `032994a0`, `03299600`, `03299760`. Access Info task tables use start=address point.
- **OFFSET CAUTION:** manager Access Info task uses object `+0x7c0` for a secondary vptr; transaction `GameTransactionBaseHttpTask::GetUrlHostName` reads an integer service index at its own `+0x7c0`. These are different classes/layouts.
- APKde exporter commits `30ab989`, `cc01dc0`, and `7000d6c` changed the scan to use these address points while exporting both start and address point. Tests #355 (`50278800401`), #356 (`50278878404`) and #357 (`50279154329`) passed.
- Ghidra Run #42 (`50279243402`) failed before e161 export: an extra brace in the Java exporter closed the surrounding scope early and caused parse errors; no artifact/native evidence was produced. APKde commit `3747096` removes the extra brace and duplicate log line and corrects the first TSV header escape. Tests #358 (`50279900269`) passed.
- Ghidra Run #43 (`50280032254`) completed/success on APKde `main` commit `3747096`; artifact `17219737763` (`GhidraOptionXrefs`, 445.0 KB). Both e161/e173 XREF TSVs resolve the four transaction address points to DATA/READ references in `SendHeartBeat`, GetCatalog owner (`FUN_027a6bbc` / `FUN_027c4b78`), `TriggerSessionRefresh`, and `TriggerGetBalance`; run logs confirm each owner decompiled successfully. However, `ros-service-index-callers.c` is still header-only: the owner pseudocode was routed to the large shared `ros-host-result-functions.c`, and the current inspection has not established constructor/factory assignments to transaction `+0x7c0`. Numeric service-index mapping remains UNKNOWN. Next isolate the eight owner bodies and trace object allocation/constructor assignments; keep manager Access Info secondary vptr `+0x7c0` distinct from transaction integer field. Conductor body/Content-Type and response-buffer lifecycle remain independent unknowns. V-Clean changes stay on `custom-server-release`; no Worker/Supabase/client/APK/native runtime modifications. Provenance: Run #43 artifact `17219737763`; Run #42 failed without artifact.
