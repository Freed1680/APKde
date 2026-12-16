## Current cross-agent continuation notice (2026-12-16)

Authoritative original APK workspace: `Freed1680/APKde` (account `Freed1680`). The private destination `Tanakorn1680/launcher-source-reconstruction` (account `tanakorn1680`) is a separate clean-source target and currently must not be assumed to contain imported source. Do not use the similarly named `Freed1680/launcher-source-reconstruction` repo. All agents must read `AGENTS.md` and `HANDOFF.txt` before work. The current language proposal is Rust + C/C++ hybrid for newly reconstructed modules, with Kotlin for Android UI and CMake/NDK build; this is not an approved wholesale migration and does not mean the original engine was Rust. Never present generated pseudocode as recovered original source. See the continuation update in `AGENTS.md` for verified run IDs, artifacts, and next actions.

# APKde — Decompile / Build / **Analyze** บน GitHub Actions (ทำงานบนมือถือได้ทั้งหมด)

ระบบนี้มีหลาย Workflow (แท็บ **Actions**):

| Workflow | ทำอะไร | สถานะ |
|---|---|---|
| **Decompile** | ถอด APK → `work/` (ระบบเดิม) | เดิม ไม่เปลี่ยนพฤติกรรม |
| **Build** | Build `work/*` → ลงชื่อ → `signed-apk` (ระบบเดิม) | เดิม + เพิ่มทางเลือกใช้ keystore ของตัวเอง/framework พิเศษ (ถ้าไม่ตั้งค่า = ทำงานเหมือนเดิม) |
| **Analyze** | เทียบ APK 2 ไฟล์ · วิเคราะห์ `hela.so`/JNI · หา Menu candidate · สร้าง Keep list · Decompile · สร้าง Repository ที่ Build ต่อได้ · Build + ลงชื่อ | เดิม |
| **Analyze Single APK (REA)** | รับ APK เดียว · วิเคราะห์ DEX/JNI/Menu · REA JADX/Apktool Evidence · Java source · Full Apktool project · Build/Sign/Verify · ส่งออก Private Repository | ใหม่ |
| **Tests** | รัน unit test ของตัววิเคราะห์ (ไม่ต้องมี APK) | ใหม่ |
| **Fix Splits** | หา/ลบ split ซ้ำใน `.xapk` (ถ้าไม่พบ = ต้นเหตุไม่ได้อยู่ในไฟล์) | ใหม่ |
| **Merge Splits** | รวมทุก split ของ `.xapk` เป็น **APK เดียว** + (เลือก) ลด minSdk + ลงชื่อ → `MergedSingle.apk` แก้ `Split ... was defined multiple times` · ติดตั้งด้วยตัวติดตั้ง APK ปกติได้ | ใหม่ |

> **ใช้ Repository แบบ Private เสมอ** (APK ของคุณจะไม่ถูกเปิดเผย) · ไม่มีการส่ง APK ไปเว็บภายนอก ทุกอย่างรันใน GitHub Actions
> ใช้กับแอปของคุณเอง หรือที่ได้รับอนุญาตให้ปรับแก้เท่านั้น

## ผลลัพธ์ของ Analyze

| ไฟล์ | คืออะไร | เมื่อไหร่มี |
|---|---|---|
| `AnalysisReport.zip` | รายงานทั้งหมด + Keep list + log (+ สาเหตุถ้า Build ล้ม) | ทุกครั้ง |
| `ModifiedProject.zip` | Repository ที่ **Full Decompile** จาก Base APK แก้แล้ว Build ต่อได้ | เมื่อ Decompile เต็มสำเร็จ |
| `ModifiedProject.apk` | APK ทดสอบที่ Build + ลงชื่อ + ตรวจแล้ว | **เฉพาะเมื่อ Build สำเร็จจริง** (ไม่มีไฟล์ปลอม/ไฟล์ว่าง) · ถ้า Base เป็นชุดแยกส่วนจะได้ `ModifiedProject.xapk` แทน |
| `ModifiedProject.xapk` | **เฉพาะ Base ที่มาจาก `.xapk`/`.apks`/`.apkm`**: ชุด APK ทั้งหมดที่ลงชื่อด้วยคีย์เดียวกันแล้วแพ็กกลับ (ดูหัวข้อ XAPK) | เมื่อ Build + ลงชื่อ + ตรวจสำเร็จ |
| `SlimDecompile.zip` | Decompile แบบย่อ (ไว้อ่าน/ค้น class เท่านั้น **ห้ามใช้ Build**) | โหมด full |

ที่เก็บในเครื่องรัน: `repo/release/output/` · ใน GitHub ดาวน์โหลดจาก **Artifacts** ท้ายหน้า Run

---

## Analyze Single APK (REA) — ใช้ APK ไฟล์เดียว

1. วาง APK ใน `input/analyze/` หรือแนบไว้ใน GitHub Release
2. เปิด **Actions → Analyze Single APK (REA) → Run workflow**
3. ใส่ชื่อไฟล์และ Release tag (ถ้าใช้ Release) แล้วเริ่มทำงาน
4. ดาวน์โหลด `AnalysisReport`, `ModifiedProject`, `JADX-Java-Source` และ APK ที่ Build/Verify ผ่านจาก Artifacts

Workflow นี้ใช้ REA สำหรับ Android static analysis, APKde สำหรับ DEX/JNI/Menu/Keep, Apktool สำหรับโปรเจกต์แก้ไขได้ และ JADX CLI สำหรับ Java source แบบ derived output โดยแยก Java source ออกจาก Apktool project

หากต้องการสร้าง Repository ส่วนตัวอัตโนมัติ ให้ตั้งค่า Actions secret `EXPORT_GITHUB_TOKEN` ที่มีสิทธิ์สร้าง Private Repository และ Push contents ในบัญชีเดียวกัน หากไม่ตั้งค่า ระบบยังสร้าง ZIP artifacts ให้ แต่จะข้ามการ Publish Repository

ข้อจำกัด: Source จาก JADX ไม่ใช่ Source Code ต้นฉบับที่รับประกันความครบถ้วน; โปรเจกต์ Build มาจาก Full Apktool decode ของ Base APK; split bundle จะยังคงมีข้อจำกัดของการแยก base/split ตามรายงาน

รายละเอียด: [Analyze Single APK (REA)](docs/ANALYZE-SINGLE-REA.md)

---

## 1) วิธีนำ APK สองไฟล์เข้า Repository

ตั้งชื่อไฟล์ง่าย ๆ เช่น `base.apk` (**Base** = ไฟล์ที่ใช้สร้างโปรเจกต์) และ `compare.apk` (ไฟล์ที่เอามาเทียบ เช่น Classic กับ PG) ชื่ออื่นก็ได้ แต่ต้องพิมพ์ให้ตรงตอนสั่งงาน
รองรับ: APK ปกติ, APK หลาย DEX, APK ที่มี native library, และ **ไฟล์ ZIP ที่บรรจุ `classes*.dex` ซึ่งแยกไว้แล้ว** (เทียบ DEX ได้ แต่สร้างโปรเจกต์ Build ไม่ได้เพราะไม่ใช่ APK)

### รองรับ `.xapk` / `.apks` / `.apkm` (ชุด APK แยกส่วน)
ใส่ไฟล์เหล่านี้เป็น `base_apk` หรือ `compare_apk` ได้เลย (ชื่อไฟล์ต้องตรงตอนสั่งงาน) ผสมกับ `.apk` ธรรมดาได้ เช่น `xapk` เทียบกับ `apk` หรือ `xapk` เทียบกับ `xapk` ระบบดูจาก **เนื้อใน** ZIP ไม่ได้ดูนามสกุล

| ขั้นตอน | สิ่งที่ระบบทำกับชุดแยกส่วน |
|---|---|
| ตรวจ/แตก | หา **APK หลัก** (ตัวที่ Manifest ไม่มี `split=`) และ split อื่น ๆ (ABI, ความละเอียดจอ, ภาษา, feature) ไม่แตกไฟล์ตามชื่อใน ZIP (ชื่ออันตราย `../` ถูกข้ามและแจ้งเตือน) |
| วิเคราะห์ (DEX/Manifest/native/JNI/Menu/Keep) | ใช้สำเนา "รวม" = APK หลัก + `lib/` และ `assets/` จาก split ทุกตัว เพื่อให้เห็น `hela.so` ที่มักอยู่ใน `config.arm64_v8a.apk` (สำเนานี้ใช้วิเคราะห์เท่านั้น ติดตั้งไม่ได้) ถ้า `lib/` ชนกัน ใช้ของ APK หลักและแจ้งเตือน |
| Decompile / ModifiedProject.zip | ถอด **APK หลักตัวเดียว** (ตัว split ไม่เข้าโปรเจกต์) มีไฟล์ `bundle-info.json` บอกว่ามาจากชุดไหน |
| Build + ลงชื่อ | Build APK หลักที่แก้แล้ว → ลงชื่อ **ทุกไฟล์ในชุดด้วยคีย์เดียวกัน** (Android ไม่ยอมติดตั้ง split ที่ลงชื่อคนละคีย์) → แพ็กกลับเป็น `ModifiedProject.xapk` ไฟล์อื่นในชุด (`manifest.json`, ไอคอน, OBB) ถูกคัดลอกตามเดิม |

ติดตั้ง `ModifiedProject.xapk` ด้วยแอปติดตั้ง split (เช่น SAI) ถ้าต้นฉบับเป็น `.apks`/`.apkm` ลองเปลี่ยนนามสกุลไฟล์ผลลัพธ์ให้ตรงถ้าแอปติดตั้งไม่รับ **ต้องถอนแอปเดิมก่อน** (คีย์ต่างจากของจริง)
ข้อจำกัด: ถ้าต้องแก้ `hela.so` ที่อยู่ใน split ABI ต้องแก้ในไฟล์ split นั้นเอง (ระบบแก้เฉพาะ APK หลัก) · code ใน feature split (ที่มี `classes*.dex`) ไม่ถูกรวมเข้าการวิเคราะห์ และแจ้งเตือนไว้ · ไฟล์ OBB ใหญ่จะถูกคัดลอกกลับเข้าชุดทำให้ผลลัพธ์ใหญ่ · ไฟล์ `.xapk` ที่ใช้เทียบ (compare) ถูกถอดเฉพาะ APK หลักด้วย

**วิธี ก — ไฟล์เล็ก (เบราว์เซอร์อัปโหลดได้ไม่เกิน ~25 MB ต่อไฟล์)**
1. เปิด Repository บน github.com (เบราว์เซอร์มือถือ โหมด "เว็บสำหรับคอม" ถ้าปุ่มไม่ขึ้น)
2. เปิดโฟลเดอร์ **`input/analyze/`** → **Add file → Upload files** → เลือก 2 ไฟล์ → **Commit changes**
   - ใช้ `input/analyze/` ไม่ใช่ `input/` เพราะไฟล์ `.apk` ใน `input/` จะไปกระตุ้น Workflow **Decompile** เดิมให้รันเอง

**วิธี ข — ไฟล์ใหญ่ (แนะนำ ใช้ได้ถึง 2 GB)**
1. **Releases → Draft a new release** → ตั้ง tag เช่น `v1` → แนบ 2 ไฟล์ APK → **Publish release**
2. ตอนสั่ง Analyze ให้ใส่ `release_tag` = `v1`
3. หมายเหตุ: Workflow **Decompile** เดิมจะถูกกระตุ้นเมื่อ Publish Release (พฤติกรรมเดิมของระบบ) ถ้าไม่ต้องการ ให้เข้า Actions แล้วกด **Cancel** ของรอบนั้นได้

## 2) วิธีเปิด GitHub Actions
เข้า Repository → แท็บ **Actions** (บนมือถือ: เลื่อนแถบแท็บไปทางขวา หรือกด `…`) ถ้าขึ้นข้อความให้เปิดใช้ workflow ให้กด **I understand my workflows, go ahead and enable them**

## 3) วิธีเลือก Workflow
แถบซ้าย (บนมือถือ: เมนู ☰ ของหน้า Actions) → กด **Analyze**

## 4) วิธีเริ่มงาน
กด **Run workflow** (ขวาบน) แล้วกรอก:

| ช่อง | ความหมาย |
|---|---|
| `base_apk` | ชื่อไฟล์ Base APK (โปรเจกต์ถูกสร้างจากไฟล์นี้) |
| `compare_apk` | ชื่อไฟล์ที่เอามาเทียบ |
| `release_tag` | ว่าง = ใช้ไฟล์ใน `input/analyze/` · ใส่ tag = ดึงจาก Release |
| `native_lib` | ชื่อ library ที่จะวิเคราะห์ (ค่าเริ่มต้น `hela.so` ทุก ABI) |
| `custom_keep` | class/package ที่ต้องการเก็บเพิ่ม คั่นด้วย `,` (ดูหัวข้อ 5) |
| `mode` | `analyze-only` = หยุดหลังรายงาน + Keep list (เพื่อให้คุณแก้ Keep list ก่อน) · `full` = ทำต่อจนถึง Decompile/Build |
| `dep_depth` | ความลึกของ dependency ใน Keep list 0–4 (ค่าเริ่มต้น 2) |
| `with_jadx` | ทำ Java อ่านง่ายใน Slim ด้วย (ช้ากว่า) |

**แนะนำให้ทำ 2 รอบ:** รอบแรก `mode = analyze-only` (เร็ว) → อ่านผล/แก้ Keep list → รอบสอง `mode = full`
ปุ่มวงกลมสีเขียว ✓ = ผ่านทั้งหมด · สีแดง ✗ = มีขั้นตอนไม่ผ่าน (รายงานและ log ยังอัปโหลดให้เสมอ — ดูข้อความ error สีแดงบอกสาเหตุ)

## 5) วิธีเพิ่ม Custom Keep
Keep list อัตโนมัติ (`keep-packages.txt`, `keep-classes.txt`) ถูก **รวม (union)** กับรายการของคุณ ไม่เขียนทับกัน เลือกได้ 3 ทาง (ใช้พร้อมกันได้):

1. ช่อง `custom_keep` ตอนสั่งงาน เช่น `com.example.game.MenuActivity, com.example.game.ui`
2. ไฟล์ **`input/analyze/custom-keep.txt`** (บรรทัดละ 1 รายการ, `#` คือ comment)
3. เอา `keep-classes.txt` / `keep-packages.txt` จากรายงานรอบก่อนมาแก้ แล้วอัปโหลดไว้ใน `input/analyze/` ชื่อเดิม — จะถูกรวมให้อัตโนมัติ

รูปแบบที่รับ:
```
com.example.game.MenuActivity        # class
com.example.game.MenuActivity$Inner  # nested class (เก็บ Outer ให้ด้วย)
com.example.game.menu                # package (รวม sub-package)
com.example.game.*                   # package แบบ wildcard
Lcom/example/game/Menu;              # แบบ descriptor ก็ได้
```
ระบบเก็บ nested class (`Outer$Inner`) และ **dependency** ของ class ที่เลือกให้ด้วย (ตามความลึก `dep_depth`, ไม่ตามเข้า `androidx.*`, `kotlin.*` ฯลฯ)
รายการที่ไม่พบใน DEX จะ **ยังถูกเก็บไว้** แต่ถูกบันทึกใน `keep-report.json` ว่า "ไม่พบ"
ข้อจำกัด: ตอนนี้ *ลบ* รายการอัตโนมัติออกจาก Keep list ไม่ได้ (เพิ่มได้อย่างเดียว) — Keep list ใช้กับ Slim เท่านั้น ส่วน **Full Decompile เก็บทุกอย่างเสมอ**

## 6) วิธีตรวจสอบผลวิเคราะห์
หน้า Run → เลื่อนลงดู **Summary** (สรุปภาพรวมอ่านบนมือถือได้ทันที) → ท้ายหน้า **Artifacts** → ดาวน์โหลด **AnalysisReport** แล้วแตก ZIP:

| ไฟล์ | อ่านเพื่ออะไร |
|---|---|
| `summary.md` | **อ่านก่อน** สรุปทุกอย่าง |
| `structure-diff.json` | ไฟล์เพิ่ม/ลบ/เปลี่ยน/เหมือนเดิม พร้อมขนาดและ SHA-256 เดิม/ใหม่ + หลักฐาน byte-level — *เปลี่ยน = hash ต่าง* (ขนาดต่างอย่างเดียวไม่นับเป็นหลักฐานว่าโค้ดเปลี่ยน) |
| `dex-diff.json` | DEX ทุกไฟล์: **structural** (DEX เพิ่ม/ลด/hash) · **class** (เพิ่ม/ลบ/เปลี่ยน/ย้าย DEX) · **method** (เพิ่ม/ลบ/เปลี่ยน ระดับ instruction) · **byte_level** — แยกกันชัดเจน |
| `smali-diff.json` | เทียบ smali ระดับ method/instruction (ใช้ผลจาก Apktool) |
| `manifest-diff.json`, `manifests.json` | Permission/Activity/Service/Receiver ที่เปลี่ยน |
| `native-report.json` | ELF/JNI ของ `hela.so` ทุก ABI (ARM64, ARMv7, x86, x86_64) |
| `jni-symbols.txt` | symbol → class → method → signature → ระดับความมั่นใจ |
| `menu-candidates.json` | class ที่น่าจะเกี่ยวกับเมนู จัดอันดับ พร้อมหลักฐาน |
| `keep-*.txt`, `keep-report.json` | Keep list และเหตุผลของแต่ละรายการ |
| `errors.log`, `logs/` | error ของแต่ละขั้นตอน, log ของ Apktool/Build |

**ระดับความมั่นใจ (ใช้ทั้งใน native-report และ menu-candidates):**

| ระดับ | ความหมายในระบบนี้ |
|---|---|
| **Confirmed** | มี symbol `Java_…` ที่ export จริง (JNI ผูกด้วยชื่อ) หรือรายการ RegisterNatives ที่ (ชื่อ+signature) ตรงกับ native method ของ class เดียวใน DEX **และ** โค้ดที่อ้างถึงตารางนั้นอ้างถึงชื่อ class นั้นด้วย (cross-reference — ทำได้เฉพาะ x86-64/ARM64) |
| **Strong Evidence** | มีรายการ JNINativeMethod ครบ (ชื่อ+signature+ตัวชี้ฟังก์ชัน) และมีการเรียก RegisterNatives ใน `JNI_OnLoad` แต่ยังพิสูจน์ความสัมพันธ์กับ class ไม่ได้ (เช่น ARMv7/x86 หรือ class ไม่อยู่ใน DEX) |
| **Candidate** | หลักฐานบางส่วน |
| **Unknown** | เห็นสัญญาณลงทะเบียนแบบ dynamic แต่กู้ข้อมูลไม่ได้ — ระบบ **ไม่เดาชื่อ class/method** (ช่อง `class` จะเป็น `null`) |

คำอย่าง Menu / Overlay / Hack / Cheat เป็น **ตัวช่วยค้นหาเท่านั้น** ชื่ออย่างเดียวได้สูงสุดระดับ Low (`hint_only: true`) ระดับ High ต้องมีหลักฐาน เช่น library ผูก native method กับ class นั้นจริง หรือ class โหลด `hela` แล้วเรียก `WindowManager.addView`

**Library ที่ถูก Strip / ไม่มี `Java_*`:** ระบบอ่านต่อจาก dynamic symbol, `JNI_OnLoad`, คำสั่งที่เรียก `RegisterNatives`, และตาราง JNINativeMethod (รองรับ relocation แบบ RELA/REL/RELR และ Android packed) ถ้ากู้ไม่ได้จะรายงานว่า *ยืนยันไม่ได้* พร้อมข้อจำกัดใน `limitations` (เช่น library ถูกเข้ารหัส/แพ็ก — ต้องใช้การตรวจจับตอนรันจริง)

## 7) วิธีดาวน์โหลด ModifiedProject.zip
หน้า Run → ท้ายหน้า **Artifacts** → แตะ **ModifiedProject** (และ **ModifiedProject-apk** ถ้า Build ผ่าน) → เบราว์เซอร์ดาวน์โหลดเป็น ZIP (ต้องล็อกอิน GitHub)

## 8) วิธีแตก ZIP บน Android
ใช้ **Files by Google** (แตะไฟล์ → Extract) หรือแอป **ZArchiver** — Artifact ของ GitHub ห่อ ZIP อีกชั้น จึงต้อง **แตก 2 ชั้น** (ได้ `ModifiedProject.zip` แล้วแตกอีกครั้ง)

## 9) วิธีแก้ Smali บน Android
โปรเจกต์อยู่ที่ `work/<ชื่อ>/` (`<ชื่อ>` = ชื่อไฟล์ Base APK ไม่รวม `.apk`):
```
work/<ชื่อ>/
  AndroidManifest.xml     แก้ Manifest
  smali/ smali_classes2/ smali_classes3/ ...   โค้ด (คงลำดับ DEX เดิม ห้ามรวมโฟลเดอร์)
  res/  assets/  lib/<abi>/*.so  unknown/  apktool.yml
```
1. หา class ที่ต้องแก้จาก `menu-candidates.json` (`class` + `source_dex` บอกว่าอยู่ `classes2.dex` = `smali_classes2/`) → path คือ `com/example/game/MenuActivity.smali`
2. เปิดแก้ด้วยแอปแก้ไขข้อความ (เช่น **Acode**, **QuickEdit**, หรือแก้บนเว็บ GitHub ด้วยไอคอนดินสอ)
3. **เพิ่ม method** — วางบล็อกนี้ในไฟล์ class ก่อนบรรทัดสุดท้าย:
```smali
.method public static hello()V
    .locals 2
    const-string v0, "TAG"
    const-string v1, "hello from smali"
    invoke-static {v0, v1}, Landroid/util/Log;->d(Ljava/lang/String;Ljava/lang/String;)I
    return-void
.end method
```
4. **เพิ่ม class** — สร้างไฟล์ `.smali` ใหม่ใน `smali*/` ตาม path ของ package (ขึ้นต้น `.class public Lcom/example/game/NewClass;` / `.super Ljava/lang/Object;`)
5. ข้อควรระวัง: ไวยากรณ์ผิดทำให้ Build ล้ม (log บอกไฟล์/บรรทัด) · `.locals`/`.registers` ต้องพอใช้ · อย่าเปลี่ยนชื่อโฟลเดอร์ `smali_classesN` · method เกิน 65,535 ต่อ DEX ต้องย้ายไปโฟลเดอร์ `smali_classesN+1`

## 10) วิธีนำโปรเจกต์กลับไป Build ผ่าน GitHub Actions

**ทางที่ 1 (แนะนำบนมือถือ ไม่ต้องอัปโหลดทีละโฟลเดอร์) — ใช้ Release + workflow Build เดิม**
1. แก้ไฟล์ใน `work/<ชื่อ>/` แล้วใช้ ZArchiver บีบอัดโฟลเดอร์ `<ชื่อ>` เป็น **`<ชื่อ>.work.zip`** (ข้างในต้องมีโฟลเดอร์ `<ชื่อ>/` อยู่ระดับบนสุด)
2. สร้าง Release ใหม่: แนบ **`<ชื่อ>.apk`** (Base APK ตัวเดิม **เปลี่ยนชื่อให้ตรง**) และ **`<ชื่อ>.work.zip`** → Publish
3. Actions → **Build** → Run workflow → `release_tag` = tag นั้น
4. ผลลัพธ์: artifact **signed-apk** (และแนบกลับเข้า Release)

   วิธีนี้ Build จะถอด `<ชื่อ>.apk` เต็ม ๆ ใหม่แล้ววางไฟล์ที่คุณแก้ทับ → ลบไฟล์ผ่านวิธีนี้ไม่ได้ (ระบบเดิมของ Build)

**ทางที่ 2 — Repository แยก (ใช้ `ModifiedProject.zip` ตามที่ได้มา)**: ต้องส่งทั้งโฟลเดอร์ขึ้น GitHub เช่นผ่านแอป git (Termux: `git add . && git commit && git push`) — เบราว์เซอร์มือถือมักอัปโหลดโฟลเดอร์ไม่ได้ เมื่อ push แล้ว Workflow **Build** (อยู่ในโปรเจกต์แล้ว) จะรันเองเมื่อมีการเปลี่ยน `work/**`

ลงชื่อ: ค่าเริ่มต้นใช้ **debug key** (ติดตั้งทับแอปจริงไม่ได้ ต้องถอนตัวเดิมก่อน) ถ้าจะใช้ key ของตัวเอง ตั้ง Secrets `KEYSTORE_B64`, `KEYSTORE_PASSWORD`, `KEY_ALIAS`, `KEY_PASSWORD` (Settings → Secrets and variables → Actions) — **ห้ามใส่ keystore ลง repo** (`.gitignore` กันไว้แล้ว)

---

## Slim Decompile ≠ Full Decompile (สำคัญ)
- **Slim** (`SlimDecompile.zip`, `scripts/slim.sh` + Keep list): เหลือเฉพาะ package/class ที่เลือก ไว้ **อ่านและค้น** class เท่านั้น ตัด assets/lib/ภาพ/โค้ดส่วนอื่นออก → **Build จาก Slim ไม่ได้**
- **Full** (`ModifiedProject`): Apktool ถอด Base APK ครบ — Manifest, smali ทุก DEX (`smali`, `smali_classes2`, …), Resources, Assets, **native library ทุก ABI**, `unknown/`, `apktool.yml` — ไม่มีการตัดอะไรทิ้ง ไม่แก้ APK ต้นฉบับ
- ถ้า APK ต้องใช้ framework พิเศษ (ไม่ใช่ id 1) ระบบจะแจ้งในโฟลเดอร์ `frameworks/` (วางไฟล์ framework `.apk` แล้ว Build จะติดตั้งให้ด้วย `apktool if`)

Workflow **Decompile** เดิมมี hook เสริม: ถ้ามี `input/analyze/keep-packages.txt` / `keep-classes.txt` อยู่ใน repo มันจะนำไปรวมกับช่อง `keep` ในโหมด Release (ถ้าไม่มีไฟล์ = ทำงานเหมือนเดิมทุกประการ)

`scripts/slim.sh` ยังใช้แบบเดิมได้ทุกอย่าง (`slim.sh <ชื่อ> [pkg1,pkg2]`) และรองรับเพิ่ม `KEEP_PACKAGES_FILE`, `KEEP_CLASSES_FILE`, `SLIM_WORK_DIR`, `SLIM_JAVA_DIR` (ดูหัวไฟล์)

## ความปลอดภัยและข้อจำกัดของเครื่องมือ
- ตรวจ ZIP path traversal (`../`, path เต็ม, ชื่อซ้ำ), ไฟล์ APK/DEX/ELF เสียหาย — รายงานเป็นคำเตือน ไม่ extract ชื่ออันตราย และ **ไม่แก้/ไม่ลบไฟล์นำเข้า**
- จำกัดขนาดไฟล์/จำนวนไฟล์/เวลา (timeout) และ RAM ของ Java (`-Xmx5g`) · ข้อมูลลับใช้ GitHub Secrets เท่านั้น
- วิเคราะห์แบบ static: ไม่ได้รันแอป; native ที่เข้ารหัส/แพ็ก/ลงทะเบียนตอนรัน จะได้ผล Unknown/Candidate
- Ghidra **ไม่ได้รวมอยู่ใน pipeline** (ELF/JNI ใช้ตัววิเคราะห์ในโปรเจกต์นี้ ตรวจเทียบกับ `readelf` เมื่อมี)
- เปรียบเทียบ DEX ระดับ method ใช้ตัวอ่าน DEX ในโปรเจกต์ (Python) ไม่ใช่ baksmali; ส่วน smali ใช้ผลจาก Apktool — ไม่เทียบ annotation / static initial value / debug info
- ชุดแยกส่วน (`.xapk`/`.apks`/`.apkm`): เขียนตามรูปแบบที่ระบบอ่านจากโค้ด ทดสอบด้วยไฟล์สังเคราะห์และตัวลงชื่อจำลอง **ยังไม่เคยลองกับ `.xapk` จริง, `apktool` จริง หรือการติดตั้งบนเครื่อง**
- ARMv7 และ x86 (32 บิต): ยังไม่มี cross-reference จึงได้สูงสุดระดับ Strong Evidence
- APK ที่ Build ได้ไม่ได้ถูกรันทดสอบบนอุปกรณ์ · ลงชื่อด้วย debug key ถ้าไม่ตั้ง Secrets

## แก้ปัญหาที่พบบ่อย
| อาการ | สาเหตุ/ทางแก้ |
|---|---|
| `input/analyze/xxx.apk not found` | ชื่อไฟล์ไม่ตรง หรือไม่ได้อัปโหลดไว้ในโฟลเดอร์ `input/analyze/` |
| `An input is not a usable APK/ZIP/DEX file` | ไฟล์เสีย/โหลดไม่ครบ อัปโหลดใหม่ |
| `Cannot use 'xxx.xapk'` | ZIP เสีย, ไม่มี APK หลัก (ทุกตัวมี `split=`), หรือชื่อ entry ซ้ำ — ข้อความบอกสาเหตุอยู่เหนือบรรทัดนี้ |
| `Signing / packing the split bundle failed` | ดู `logs/pack.log` และ `logs/sign.log` ใน AnalysisReport (ไม่มี `ModifiedProject.xapk` ปลอม) |
| `Full decode of the base APK failed` | Apktool ถอดไม่ได้ (ดู `logs/apktool-base.log` ใน AnalysisReport) — รายงานวิเคราะห์ยังใช้ได้ |
| Test build FAILED | ดู `build-error.txt` (บอกกลุ่มสาเหตุ: framework / resource / arsc / smali / หน่วยความจำ) — `ModifiedProject.zip` ยังได้ไว้แก้ |
| ไม่มี `ModifiedProject.apk` | Build หรือลงชื่อ/ตรวจ ไม่ผ่าน — ระบบไม่สร้างไฟล์ปลอม |
| รอนาน | APK ใหญ่; Decode ใช้ได้สูงสุด 50 นาที, Build 60 นาที |

## สำหรับผู้พัฒนา
- โค้ดวิเคราะห์: `analyzer/apkanalyzer/` (Python stdlib ล้วน) · รันเอง: `cd analyzer && python3 -m apkanalyzer analyze --base a.apk --other b.apk --out analysis`
- ทดสอบ: Actions → **Tests** หรือ `cd analyzer && python3 -m unittest discover -s tests -p 'test_*.py'`
- สคริปต์: `scripts/prepare_bundle.py` (แตก/รวม xapk สำหรับวิเคราะห์), `scripts/pack_bundle.py` (เตรียมชุด + แพ็ก xapk กลับหลังลงชื่อ), `scripts/assemble_project.py` (ประกอบ ModifiedProject), `scripts/verify_apk.py` (ตรวจ APK), `scripts/build_report.py` (จัดกลุ่มสาเหตุ Build ล้ม)

---

# ส่วนเดิมของโปรเจกต์ (ไม่เปลี่ยนแปลง)

## apk-actions (README เดิม)

Decompile / rebuild APKs with GitHub Actions. Nothing to install locally.
**Use a PRIVATE repo** (your APKs would otherwise be public).

### A) Small APK (under ~50 MB): use input/
1. Put `app.apk` in `input/`, push -> **Decompile** runs, commits the full `work/app/`.
2. Edit `work/app/`, push -> **Build** runs.
3. Download artifact `signed-apk` from the run page.

### B) Large APK: use a Release (slim, source-like project)
1. Releases > Draft a new release > new tag (e.g. `v1`) > attach `app.apk` > **Publish**.
   Keep `app.apk` on the release: Build needs it.
2. **Decompile** runs automatically and attaches two SMALL files to the release:
   - `app.work.zip`  the editable project (what you rebuild from):
     `AndroidManifest.xml`, `apktool.yml`, `res/**/*.xml`, and `smali*/` of YOUR packages only
   - `app.src.zip`   readable Java (jadx Gradle project) of your packages, for reading only
   Not included: assets, native libs, images, third-party library code.
3. Edit files in `app.work.zip` (only what you need; or put just the changed files, same paths,
   into a `fix.patch.zip`).
4. Re-upload `app.work.zip` (or `fix.patch.zip`) to the release.
5. Actions > **Build** > Run workflow > enter the tag. Build decodes the original `app.apk` in
   full, lays your edited files on top, rebuilds and signs it. Result: artifact `signed-apk`,
   also attached to the release.

By default "your packages" = the `package` in the manifest (e.g. `com.example.myapp`).
If the app code lives elsewhere, run Decompile manually (Actions > Decompile > Run workflow) and
fill `keep`, e.g. `com.example.myapp,com.example.core`.

### Limits (be aware)
- The original source code cannot be recovered from an APK. `app.src.zip` is jadx's best guess:
  often has errors and is NOT meant to be compiled back. Rebuilding works through smali.
- Edits cannot delete files (they are laid on top of the original). Changing images/assets:
  put the new file in a patch zip with the same path as in the original decode.
- Signed with a debug key: different signature from the original. Uninstall the original first;
  apps that check signatures / Play Integrity may refuse to run.
- Heavily obfuscated or tamper-protected apps may fail to rebuild.
- Use only on your own apps or with permission.
