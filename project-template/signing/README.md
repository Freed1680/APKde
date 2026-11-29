# Signing (ลงชื่อ APK)

**ห้ามเอา keystore / รหัสผ่านใส่ใน repository นี้** (ไฟล์ .jks, .keystore ถูกกันไว้ใน .gitignore แล้ว)

ค่าเริ่มต้น: workflow `Build` ลงชื่อด้วย **debug key** ของ uber-apk-signer — ใช้ติดตั้งทดสอบได้ แต่ไม่ใช่ key ของผู้พัฒนาเดิม
ดังนั้น APK ที่ได้จะ **อัปเดตทับแอปต้นฉบับไม่ได้** (ต้องถอนการติดตั้งตัวเดิมก่อน)

ถ้าต้องการใช้ key ของตัวเอง ให้ตั้ง **Secrets** ใน GitHub: Settings → Secrets and variables → Actions → New repository secret

| Secret | ค่า |
|---|---|
| `KEYSTORE_B64` | ไฟล์ keystore แปลงเป็น base64 (`base64 -w0 my.jks`) |
| `KEYSTORE_PASSWORD` | รหัสผ่าน keystore |
| `KEY_ALIAS` | alias ของ key |
| `KEY_PASSWORD` | รหัสผ่านของ key |

ถ้าตั้งครบทั้ง 4 ตัว workflow จะใช้ key นั้นโดยอัตโนมัติ ถ้าไม่ตั้ง จะใช้ debug key
