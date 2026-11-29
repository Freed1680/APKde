"""Human-readable summary.md (Thai headings, technical terms in English)."""
import os


def _row(*cells):
    return "| " + " | ".join(str(c) for c in cells) + " |"


def write_summary(out, index, sd, dd, cand, nat, man):
    L = ["# สรุปผลวิเคราะห์ APK (AnalysisReport)", "",
         "ไฟล์ละเอียดอยู่ใน JSON ข้าง ๆ ไฟล์นี้ — ไฟล์นี้เป็นแค่ภาพรวมสำหรับอ่านบนมือถือ", ""]
    L += ["- Base APK: `%s`" % os.path.basename(index["base"]), "- Compare APK: `%s`" % os.path.basename(index["other"]),
          "- Library เป้าหมาย: `%s`" % index["lib"], "- apkanalyzer เวอร์ชัน " + index.get("version", "?"), ""]
    probs = [i for t in ("base", "other") for i in index["inputs"][t]["issues"] if i["level"] in ("warning", "error")]
    if probs:
        L += ["## ข้อควรระวังของไฟล์นำเข้า", ""]
        L += ["- [%s] %s%s" % (p["level"], p["message"], " (`%s`)" % p["entry"] if p.get("entry") else "") for p in probs[:30]] + [""]
    if sd:
        s = sd["summary"]
        L += ["## 1) โครงสร้างไฟล์ (Structure)", "",
              "เพิ่ม %d · ลบ %d · เปลี่ยน (hash ต่าง) %d · เหมือนเดิม %d" % (s["added"], s["removed"], s["changed"], s["same"]), "",
              "> ขนาดไฟล์ที่ต่างกันไม่ได้พิสูจน์ว่าโค้ดเปลี่ยน — ตัดสินจาก hash และผลเทียบ DEX ด้านล่าง", ""]
        ch = [e for e in sd["entries"] if e["status"] == "changed"][:25]
        if ch:
            L += [_row("ไฟล์", "ขนาดเดิม", "ขนาดใหม่", "หมายเหตุ"), _row("---", "---", "---", "---")]
            L += [_row("`%s`" % e["name"], e["size_a"], e["size_b"], e.get("note", "")) for e in ch] + [""]
    if dd:
        st, cl, me = dd["structural"], dd["class"], dd["method"]
        L += ["## 2) DEX", "",
              "DEX เพิ่ม: %s · ลบ: %s · เปลี่ยน: %s" % (st["dex_added"] or "-", st["dex_removed"] or "-", st["dex_changed"] or "-"),
              "", "Class: เพิ่ม %d · ลบ %d · เปลี่ยน %d · ย้ายข้าม DEX %d · เหมือนเดิม %d" % (
                  cl["added"]["count"], cl["removed"]["count"], cl["changed"]["count"], cl["moved_between_dex"]["count"], cl["unchanged_count"]),
              "", "Method (ใน class ที่เปลี่ยน): เพิ่ม %d · ลบ %d · เปลี่ยน %d" % (me["added_total"], me["removed_total"], me["changed_total"]), ""]
        if dd["raw_hash_differs_but_classes_identical"]:
            L += ["DEX ที่ hash ต่างแต่ class/method เหมือนกันทุกตัว (แค่จัดเรียงใหม่): %s" % ", ".join(dd["raw_hash_differs_but_classes_identical"]), ""]
    L += ["## 3) Native library / JNI", ""]
    for tag in ("base", "other"):
        t = nat[tag]["target"]
        if not t:
            L.append("- %s: ไม่พบ `%s`" % (tag, index["lib"]))
            continue
        for r in t:
            rn = r.get("register_natives", {})
            L.append("- %s `%s` [%s]: JNI exports %d · JNI_OnLoad %s · RegisterNatives: %s · registered methods %d%s" % (
                tag, r["entry"], r.get("abi"), len(r.get("jni_exports", [])), "มี" if r.get("jni_onload", {}).get("present") else "ไม่มี",
                rn.get("status", "-"), len(r.get("registered_methods", [])), " · **%s**" % r["error"] if r.get("error") else ""))
    L.append("")
    L += ["## 4) Menu candidates (จัดอันดับจากหลักฐาน ไม่ใช่จากชื่อ)", ""]
    top = cand["candidates"][:15]
    if top:
        L += [_row("ระดับ", "คะแนน", "Class", "เหตุผลหลัก"), _row("---", "---", "---", "---")]
        L += [_row(c["confidence"], c["score"], "`%s`" % c["class"], (c["reasons"][0] if c["reasons"] else "")) for c in top]
    else:
        L.append("ไม่พบ candidate ที่มีหลักฐานพอ")
    L += ["", "รวม %d candidates (ดู `menu-candidates.json`)" % cand.get("candidates_total", 0), ""]
    k = index.get("keep")
    if k:
        L += ["## 5) Keep list", "", "- keep-packages.txt: %d รายการ · keep-classes.txt: %d รายการ" % (k["packages"], k["classes"]),
              "- รายการที่ผู้ใช้เพิ่มเอง: %d (ไม่พบใน DEX: %d)" % (k["user_entries"], k["unmatched_user_entries"])]
        if k["dependency_truncated"]:
            L.append("- ⚠️ dependency ถูกตัดตามเพดาน max_classes — เพิ่มรายการเองได้ใน custom-keep.txt")
        L.append("")
    if index["errors"]:
        L += ["## ⚠️ ขั้นตอนที่ล้มเหลว", ""] + ["- %s" % e["error"] for e in index["errors"]] + ["", "รายละเอียดใน `errors.log`", ""]
    with open(os.path.join(out, "summary.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
