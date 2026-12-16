# HANDOFF — Custom Server / ROS Online Integration

> **ขอบเขตไฟล์นี้:** handoff เฉพาะงานเชื่อมต่อเกมกับเซิร์ฟเวอร์ที่ผู้ใช้ดูแลเอง (GWSC + ROS/transaction service) เท่านั้น  
> **ห้ามสับสนกับ:** HANDOFF.txt หลักซึ่งครอบคลุมงาน APK/source reconstruction โดยรวม และ docs/NATIVE-ROS-INVESTIGATION.md ซึ่งเป็นบันทึกผล reverse engineering เชิงเทคนิค  
> **ให้ AI/agent ทุกตัวอ่านไฟล์นี้ก่อนเริ่มงานหรือแก้ไขไฟล์ใน scope นี้** และอัปเดตไฟล์นี้ทุกครั้งที่มีความคืบหน้าที่ตรวจสอบได้

**อัปเดตล่าสุด:** 2026-12-16  
**Repo หลัก:** Freed1680/APKde, branch main, account Freed1680  
**เป้าหมายผู้ใช้:** ให้เกมเชื่อมต่อ Online ผ่านเซิร์ฟเวอร์ที่ผู้ใช้ดูแลเอง ไม่ใช่ Rockstar Online

## 1. กติกาการทำงานร่วมกัน (สำคัญ)

1. ก่อนทำงาน ให้อ่านไฟล์นี้ก่อนเสมอ และอ่าน AGENTS.md รวมถึง docs/NATIVE-ROS-INVESTIGATION.md เมื่อจำเป็นต้องใช้หลักฐานระดับ repo/native.
2. ไฟล์นี้เป็น handoff เฉพาะงาน Custom Server/ROS เท่านั้น อย่านำสถานะงาน source reconstruction, APK merge, trainer หรือ repo อื่นมาปะปน.
3. ทุกครั้งที่ได้ความคืบหน้าใหม่ ให้แก้ไขส่วน สถานะล่าสุด, หลักฐานที่ยืนยันแล้ว, สิ่งที่ยังไม่ทราบ, และงานถัดไป ในไฟล์นี้ใน commit เดียวกับงานเอกสารที่เกี่ยวข้องถ้าทำได้.
4. แยกข้อเท็จจริงเป็น CONFIRMED, INFERENCE, UNKNOWN; ระบุ build/version, address, artifact/run ID และไฟล์หลักฐาน. ห้ามเลื่อน inference เป็น confirmed โดยไม่มีหลักฐานใหม่.
5. ห้ามอ้างว่า Online ใช้งานได้, ROS API สมบูรณ์, หรือ build/test ผ่าน หากยังไม่มีผลยืนยันจริง.
6. อย่าแก้ Worker ให้รองรับ endpoint ที่เดาจากชื่อ symbol หรืออย่าสร้าง URL/schema เองก่อนกู้ contract จาก client.
7. เป้าหมายคือ compatibility กับบริการ custom ที่ผู้ใช้ได้รับอนุญาตให้ดูแล ไม่ใช่การหลบเลี่ยง ban, privilege enforcement หรือระบบป้องกันของ Rockstar; ห้าม patch เพื่อปิด/ข้าม ban checks.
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

## 3. สถานะล่าสุด (2026-12-16)

### Launcher / Ticket

- **CONFIRMED:** Login และรับ ticket จาก GWSC ผ่าน /game-launch ได้; ผู้ใช้รายงานว่าเข้าเกมได้แล้ว ไม่ต้องให้ผู้ใช้ login ซ้ำเพื่อทดสอบเส้นทางเดิม.
- **CONFIRMED:** Ticket ถูกส่งเข้า Native Activity เป็น GTAV_LAUNCH_TOKEN; email เป็น GTAV_LAUNCH_EMAIL.
- **CONFIRMED:** -rosHost=<host> ถูกเพิ่มใน launch arguments.
- **UNKNOWN:** Native Engine function ที่อ่าน GTAV_LAUNCH_TOKEN โดยตรงและวิธีนำ ticket ไปแลก/ตรวจสอบกับ ROS service.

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
- **UNKNOWN:** ใครเป็น writer/populator ของ rage::rlRosServiceAccessTokenStore, Access Info มาจาก ticket หรือ response ใด, token format, service indices, full endpoint, HTTP verb mapping และ request/response schemas.
- **UNKNOWN:** UsesGSToken, UseHttps และ GTAV_LAUNCH_TOKEN native consumer path ยังต้องกู้เพิ่ม.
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
- **NEXT:** อ่าน pseudocode รอบ write/read ของ DAT_0479c3b8 / DAT_047d17b8, เทียบ e161/e173, แล้วตาม call/data-flow จาก object ที่ helper คืนค่าไปยัง rlRosServiceAccessTokenStore. ตรวจ selector DAT_0338c0cc แยกต่างหาก.

## 4. สิ่งที่ยังไม่สำเร็จ / ห้ามกล่าวอ้าง

1. ยังไม่ได้พิสูจน์ว่า ROS transaction requests วิ่งไป host ที่ตั้งผ่าน -rosHost.
2. ยังไม่มี ROS service API contract ที่ครบ (base URL, route, HTTP method, headers, auth/token, body, response, errors).
3. ยังไม่ได้ทำ custom ROS service ที่ตอบ transaction requests ได้จริง.
4. ยังไม่ได้พิสูจน์ว่า Online session start / heartbeat / restart / catalog / balance ทำงานกับ server ของผู้ใช้.
5. ยังไม่ได้พิสูจน์ว่า ban notice มีสาเหตุจาก host routing หรือ custom server. ห้าม patch ข้าม ban/privilege enforcement.
6. ห้ามบอกว่าเกม Online สำเร็จเพียงเพราะ launcher login ได้หรือเกมเข้าเมนูได้.

## 5. งานถัดไปตามลำดับ

1. ใช้ artifact 17013952765 อ่าน ros-host-result-functions.c รอบฟังก์ชัน rlInit และ call sites ที่อ่าน global; ระบุ writers, readers, field offsets, object types และ cross-version mapping.
2. ตาม object ที่คืนจาก FUN_02d21dfc / FUN_02d21f40 ไปยัง call FUN_02e7d008 และ memory region ที่เกี่ยวข้อง; ห้ามตั้งชื่อ object เป็น AccessInfo จนกว่าจะมีหลักฐาน.
3. หา constructor/writer ของ rlRosServiceAccessTokenStore และทุก call site ของ GetAccessInfoForService; ค้นหา path ที่เติม hostname/token/validity.
4. ไล่จาก GTAV_LAUNCH_TOKEN environment access (getenv/environment wrapper) ไปยัง parser/consumer และดูว่ามีการสร้าง Access Info หรือไม่.
5. แยก RAGE Cloud URL path กับ transaction URL path; พิสูจน์ host selection ของแต่ละเส้นทางจาก data-flow.
6. เมื่อกู้ contract ได้แล้ว ค่อยออกแบบแยก config GWSC_API_HOST และ ROS_SERVICE_HOST และ implement Worker/API ที่จำเป็น. อย่าเปลี่ยน config architecture หรือ deploy guessed endpoint ก่อนข้อ 1–5.
7. ทดสอบทีละระดับ: ticket issuance → native token consumption → ROS service access info → transaction request/response → session lifecycle. บันทึก log ที่ไม่เปิดเผย token/secret.

## 6. แหล่งหลักฐานและลิงก์

- Native investigation notes: [docs/NATIVE-ROS-INVESTIGATION.md](NATIVE-ROS-INVESTIGATION.md)
- Latest XREF artifact run #13: https://github.com/Freed1680/APKde/actions/runs/49828491971
- Source repo: https://github.com/Freed1680/APKde
- Related Worker repo: https://github.com/Xddx1680/gwsc
- Older option parser artifact run #12: https://github.com/Freed1680/APKde/actions/runs/49827616143

**เมื่อ AI ตัวใหม่เข้ามารับช่วง:** ให้เริ่มจากส่วนนี้และงานข้อ 1 ในหัวข้อ 5 เท่านั้น อย่าเริ่ม reverse engineer ใหม่ตั้งแต่ต้น และอย่าแก้ HANDOFF.txt หลักเพื่อบันทึกความคืบหน้าของงาน ROS นี้ เว้นแต่เป็นการเพิ่ม cross-reference สั้น ๆ ที่จำเป็นจริง ๆ.
