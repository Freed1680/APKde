# ModifiedProject: {{NAME}}

โปรเจกต์นี้สร้างอัตโนมัติจากการ **Full Decompile** ของ APK ฐาน (`{{NAME}}`) ด้วย Apktool — แก้ไขแล้ว Build ต่อได้เลย
**ไม่ต้องวิเคราะห์ APK ใหม่ทุกครั้ง**

- Package: `{{PACKAGE}}`
- Smali: {{SMALI_DIRS}} (คงเลขลำดับ DEX เดิมไว้ ห้ามรวมโฟลเดอร์เอง)
- Native library (ABI): {{ABIS}}
- สร้างเมื่อ: {{DATE}}

## โครงสร้าง

| ที่ | คืออะไร |
|---|---|
| `work/{{NAME}}/` | โปรเจกต์ Apktool: `AndroidManifest.xml`, `smali*/`, `res/`, `assets/`, `lib/`, `unknown/`, `apktool.yml` |
| `.github/workflows/build.yml` | Workflow **Build**: Build ทุกโฟลเดอร์ใน `work/` → ลงชื่อ → อัปโหลด `signed-apk` |
| `keep/` | Keep list (`keep-packages.txt`, `keep-classes.txt`), `jni-symbols.txt`, `menu-candidates.json` |
| `analysis/` | รายงานวิเคราะห์ทั้งหมด (`summary.md` อ่านก่อน) |
| `frameworks/` | (มีเฉพาะเมื่อแอปต้องใช้ framework พิเศษ) วางไฟล์ framework `.apk` ที่นี่ |
| `signing/README.md` | วิธีลงชื่อด้วย key ของตัวเอง (ห้ามใส่ keystore ใน repo) |
| `scripts/verify_apk.py` | ตรวจว่า APK ที่ได้เป็น APK จริง |
| `trainer-menu/` | template เมนูเทรนเนอร์ **ว่าง** (smali: ปุ่มลอย + แผงว่าง) อยู่นอก `work/` จึงไม่แก้เกมจนกว่าคุณจะนำไปใส่เอง — อ่าน `trainer-menu/README-TH.md` |

## วิธี Build (ทำบนมือถือได้ทั้งหมด)

1. แตก ZIP นี้ แล้วอัปโหลดไฟล์ทั้งหมดขึ้น GitHub repository ของคุณ (ใช้ **Private** ถ้า APK ไม่ควรเผยแพร่)
   - ถ้าไฟล์ใดใหญ่เกิน 100 MB (เช่น `.so` หรือ asset ใหญ่) GitHub จะไม่รับตรง ๆ → ดู README หลักหัวข้อ "ไฟล์ใหญ่"
2. แก้ไฟล์ใน `work/{{NAME}}/` เช่น `.smali`, `res/`, `AndroidManifest.xml` (แก้ในเว็บ GitHub ได้: เปิดไฟล์ → ไอคอนดินสอ)
3. Commit → workflow **Build** รันเองเมื่อมีการ push ที่แตะ `work/**` (หรือไปแท็บ Actions → Build → Run workflow)
4. เมื่อเสร็จ ดาวน์โหลด artifact **signed-apk**

## ข้อจำกัดที่ต้องรู้

- APK ถูกลงชื่อด้วย debug key ถ้าไม่ตั้ง Secrets → ติดตั้งทับแอปตัวจริงไม่ได้ (ดู `signing/README.md`)
- แอปที่ป้องกัน/ทำ obfuscate resources.arsc หรือ DEX อาจ Build ไม่ผ่าน — ดู `build-error.txt` ใน artifact เพื่อหาสาเหตุ
- smali ที่เขียนผิดไวยากรณ์ทำให้ Build ล้ม (log จะบอกไฟล์และบรรทัด)
- แอปที่ตรวจลายเซ็นตัวเองจะไม่ทำงานเมื่อเปลี่ยน key
- เครื่องมือทำงานแบบ static: ไม่ได้รันแอปและไม่ได้ทดสอบว่า APK ที่ Build ได้ทำงานถูกต้องบนอุปกรณ์

ใช้เฉพาะกับแอปของคุณเอง หรือที่ได้รับอนุญาตให้ปรับแก้เท่านั้น
