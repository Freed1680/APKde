# Trainer Menu (template ว่าง)

เมนูเปล่าแบบ smali: ปุ่ม **MENU** ลอยมุมซ้ายบน + แผงเมนูที่ **ว่าง** (แตะ MENU เพื่อเปิด/ปิด) ยังไม่มีฟังก์ชันใด ๆ

- โฟลเดอร์นี้อยู่ **นอก** `work/` จึง **ไม่แก้เกม** จนกว่าคุณจะนำไปใส่เองตามขั้นตอนด้านล่าง
- ไม่ต้องขอสิทธิ์เพิ่ม (ใส่ view เข้า Activity ของเกมเอง ไม่ใช้หน้าต่างลอยของระบบ)
- **ยังไม่เคยทดสอบ** กับ Apktool จริงหรือบนเครื่อง เขียนตามไวยากรณ์ smali ของ Apktool ถ้า Build ล้ม log จะบอกไฟล์/บรรทัด

## ไฟล์

| ไฟล์ | หน้าที่ |
|---|---|
| `smali/com/apkde/trainer/TrainerMenu.smali` | `attach(Activity)` สร้างปุ่ม+แผง (เพิ่มครั้งเดียว เรียกซ้ำได้), `toggle()` เปิด/ปิดแผง |
| `smali/com/apkde/trainer/TrainerMenu$Toggle.smali` | ตัวฟังการแตะปุ่ม MENU |
| `smali/com/apkde/trainer/TrainerItems.smali` | **จุดต่อเติม** `register(Context, LinearLayout)` ว่างอยู่ ใส่รายการเมนูที่นี่ |

## ติดตั้ง (3 ขั้น)

1. คัดลอกโฟลเดอร์ `com/` ใน `trainer-menu/smali/` ไปไว้ใน `work/<ชื่อ>/smali_classesN/` (เลือกโฟลเดอร์ smali ที่มีอยู่แล้ว ห้ามเปลี่ยนเลขลำดับหรือรวมโฟลเดอร์) ผลลัพธ์: `work/<ชื่อ>/smali_classesN/com/apkde/trainer/*.smali`
2. เลือก Activity ที่จะแปะ: ดู `keep/menu-candidates.json` (เอาที่ระดับความมั่นใจสูงและต้องเป็น Activity ที่ประกาศใน `AndroidManifest.xml`) หรือใช้ Activity ที่เป็น `LAUNCHER` แล้วเปิดไฟล์ `.smali` ของมัน เพิ่มบรรทัดนี้ใน `onResume()V` **ต่อจาก** `invoke-super`:
   ```smali
   invoke-static {p0}, Lcom/apkde/trainer/TrainerMenu;->attach(Landroid/app/Activity;)V
   ```
   ถ้า class ไม่มี `onResume` ให้เพิ่ม (แทน `<Super>` ด้วยชื่อ superclass จากบรรทัด `.super` ของไฟล์นั้น):
   ```smali
   .method public onResume()V
       .locals 0
       invoke-super {p0}, L<Super>;->onResume()V
       invoke-static {p0}, Lcom/apkde/trainer/TrainerMenu;->attach(Landroid/app/Activity;)V
       return-void
   .end method
   ```
3. Commit → workflow **Build** รันเอง → ดาวน์โหลด `signed-apk`

## เพิ่มรายการเมนู

แก้ `TrainerItems.register`: `p0` = Context, `p1` = แผง (LinearLayout แนวตั้ง) สร้าง View แล้วเรียก `addView` ใส่แผง (ถ้าใช้รีจิสเตอร์เพิ่มให้เพิ่ม `.locals`)

## ข้อจำกัด

- ตำแหน่งปุ่ม/แผงใช้หน่วยพิกเซลคงที่ (ปุ่ม: ซ้าย 16 บน 120 · แผง: ซ้าย 16 บน 220) ปรับตัวเลขใน `attach` ถ้าจอต่างไป
- ถ้า Activity ที่เลือกไม่ได้ทำงานตอนเกมแสดงผล (เช่น เป็นแค่หน้าโหลด) เมนูจะไม่โผล่ในเกม ให้เลือก Activity อื่น
- dex หนึ่งไฟล์รับ id ได้จำกัด (65,536 รายการต่อประเภท) ถ้า dex ของ Activity เต็ม Build จะล้มด้วย `Unsigned short value out of range: 65536` (ป้าย smali-syntax ใน build_report อาจจะเข้าใจผิด) — workflow **Add Trainer Menu** อ่านจำนวน id จาก APK แล้วเลือก dex ที่ยังมีที่ว่างให้เอง (ไล่ไปที่ superclass ถ้าจำเป็น)
- เมนูว่างนี้ไม่ได้แก้ค่าหรือหน่วยความจำของเกม

ใช้เฉพาะกับแอปของคุณเอง หรือที่ได้รับอนุญาตให้ปรับแก้เท่านั้น
