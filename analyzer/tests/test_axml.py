import unittest
from helpers import *
from apkanalyzer import axml


class ManifestTests(unittest.TestCase):
    def test_utf16_and_utf8_pools(self):
        for utf8 in (False, True):
            m = axml.parse_manifest(manifest("com.example.game", activities=[".Main", "com.example.game.MenuActivity"], services=[".Float"],
                                             receivers=["Rcv"], permissions=["android.permission.SYSTEM_ALERT_WINDOW"], launcher=".Main",
                                             debuggable=True, utf8=utf8))
            self.assertEqual((m["package"], m["version_code"], m["min_sdk"], m["target_sdk"]), ("com.example.game", "1", "21", "33"))
            acts = {a["name"]: a for a in m["components"]["activities"]}
            self.assertEqual(sorted(acts), ["com.example.game.Main", "com.example.game.MenuActivity"])
            self.assertTrue(acts["com.example.game.Main"]["launcher"])
            self.assertEqual(acts["com.example.game.Main"]["exported"], "true")
            self.assertEqual([s["name"] for s in m["components"]["services"]], ["com.example.game.Float"])
            self.assertEqual([r["name"] for r in m["components"]["receivers"]], ["com.example.game.Rcv"])    # bare name -> package-qualified
            self.assertEqual(m["application"]["debuggable"], "true")
            self.assertEqual(m["uses_permissions"], ["android.permission.SYSTEM_ALERT_WINDOW"])

    def test_attribute_names_recovered_from_resource_ids(self):
        ids = {"name": 0x01010003, "exported": 0x01010010}
        m = axml.parse_manifest(manifest("a.b", activities=["a.b.Main"], launcher="a.b.Main", resource_ids=ids))
        self.assertEqual(m["components"]["activities"][0]["name"], "a.b.Main")
        self.assertEqual(m["components"]["activities"][0]["exported"], "true")

    def test_plain_text_manifest_from_apktool(self):
        txt = b'<?xml version="1.0"?><manifest xmlns:android="http://schemas.android.com/apk/res/android" package="p.q"><application><activity android:name=".A"/></application></manifest>'
        m = axml.parse_manifest(txt)
        self.assertEqual((m["package"], m["components"]["activities"][0]["name"]), ("p.q", "p.q.A"))

    def test_garbage_raises_axml_error(self):
        for bad in (b"", b"\x03\x00\x08\x00\xff\xff\xff\x7f", b"\x03\x00" + b"\x00" * 10, b"<html/>", b"\x00" * 50):
            with self.assertRaises(axml.AxmlError):
                axml.parse_manifest(bad)

    def test_manifest_diff(self):
        a = axml.parse_manifest(manifest("p", activities=[".A"], permissions=["x.INTERNET"], launcher=".A"))
        b = axml.parse_manifest(manifest("p", activities=[".A", ".B"], services=[".S"], permissions=["x.INTERNET", "x.OVERLAY"], launcher=".A",
                                         version_code=2, debuggable=True))
        d = axml.diff_manifest(a, b)
        self.assertEqual(d["permissions_added"], ["x.OVERLAY"])
        self.assertEqual(sorted(c["name"] for c in d["components_added"]), ["p.B", "p.S"])
        self.assertEqual(d["version"]["b"][0], "2")
        self.assertIn("debuggable", d["application_changed"])

    def test_layout_summary(self):
        s = axml.layout_summary(axml.parse_xml(layout(("com.example.game.FloatMenu", None), ("TextView", "Mod Menu"), ("Button", None))))
        self.assertEqual(s["custom_views"], ["com.example.game.FloatMenu"])
        self.assertEqual(s["texts"], ["Mod Menu"])


if __name__ == "__main__":
    unittest.main()
