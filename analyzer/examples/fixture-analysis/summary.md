# สรุปผลวิเคราะห์ APK (AnalysisReport)

ไฟล์ละเอียดอยู่ใน JSON ข้าง ๆ ไฟล์นี้ — ไฟล์นี้เป็นแค่ภาพรวมสำหรับอ่านบนมือถือ

- Base APK: `base.apk`
- Compare APK: `other.apk`
- Library เป้าหมาย: `hela.so`
- apkanalyzer เวอร์ชัน 1.0.0

## 1) โครงสร้างไฟล์ (Structure)

เพิ่ม 2 · ลบ 0 · เปลี่ยน (hash ต่าง) 5 · เหมือนเดิม 1

> ขนาดไฟล์ที่ต่างกันไม่ได้พิสูจน์ว่าโค้ดเปลี่ยน — ตัดสินจาก hash และผลเทียบ DEX ด้านล่าง

| ไฟล์ | ขนาดเดิม | ขนาดใหม่ | หมายเหตุ |
| --- | --- | --- | --- |
| `AndroidManifest.xml` | 1676 | 2132 |  |
| `META-INF/CERT.RSA` | 1 | 1 | signing metadata: expected to differ when an APK is re-signed; not a code change by itself |
| `assets/cfg.json` | 7 | 7 | same size, different content (hash differs) |
| `classes.dex` | 864 | 816 |  |
| `lib/x86_64/hela.so` | 14160 | 15552 |  |

## 2) DEX

DEX เพิ่ม: ['classes2.dex'] · ลบ: - · เปลี่ยน: ['classes.dex']

Class: เพิ่ม 4 · ลบ 1 · เปลี่ยน 1 · ย้ายข้าม DEX 0 · เหมือนเดิม 2

Method (ใน class ที่เปลี่ยน): เพิ่ม 0 · ลบ 0 · เปลี่ยน 1

## 3) Native library / JNI

- base `lib/x86_64/hela.so` [x86_64]: JNI exports 2 · JNI_OnLoad มี · RegisterNatives: Strong Evidence · registered methods 2
- other `lib/x86_64/hela.so` [x86_64]: JNI exports 3 · JNI_OnLoad มี · RegisterNatives: Confirmed · registered methods 2

## 4) Menu candidates (จัดอันดับจากหลักฐาน ไม่ใช่จากชื่อ)

| ระดับ | คะแนน | Class | เหตุผลหลัก |
| --- | --- | --- | --- |
| High | 25 | `com.example.game.MenuActivity` | library hela.so binds native openMenu (exported Java_* symbol, Confirmed) |
| High | 18 | `com.example.game.FloatMenu` | library hela.so binds native nativeInit (RegisterNatives table, Confirmed) |
| High | 10 | `com.example.game.Native_Util` | library hela.so binds native do_it (exported Java_* symbol, Confirmed) |
| Medium | 6 | `com.example.game.MainActivity` | references class(es) with native methods: com.example.game.MenuActivity |
| Low | 5 | `com.example.game.FloatMenu$Item` | name/package contains search hint(s) ['float', 'menu'] (hint only, not proof) |
| Low | 4 | `com.example.game.menu.Theme` | name/package contains search hint(s) ['menu'] (hint only, not proof) |

รวม 6 candidates (ดู `menu-candidates.json`)

## 5) Keep list

- keep-packages.txt: 2 รายการ · keep-classes.txt: 5 รายการ
- รายการที่ผู้ใช้เพิ่มเอง: 1 (ไม่พบใน DEX: 0)

