import unittest
from helpers import *
from apkanalyzer import keep, menu
from apkanalyzer.dex import DexFile


def classes_of(*cl):
    return {c.name: c for c in DexFile(build_dex(list(cl))).classes()}


def invoke(owner, name="f", proto="()V"):
    return Code(2, 1, 1).invoke_static(owner, name, proto).return_void()


class KeepTests(unittest.TestCase):
    def setUp(self):
        self.classes = classes_of(
            cls("Lcom/game/ui/Menu;", methods=[meth("show", code=invoke("Lcom/game/core/Engine;"))]),
            cls("Lcom/game/ui/Menu$Item;", methods=[meth("a")]),
            cls("Lcom/game/ui/Menu$Item$Deep;", methods=[meth("a")]),
            cls("Lcom/game/ui/MenuOther;", methods=[meth("a")]),                     # prefix collision: must NOT be pulled in as nested
            cls("Lcom/game/core/Engine;", methods=[meth("run", code=invoke("Lcom/game/util/Helper;"))]),
            cls("Lcom/game/util/Helper;", methods=[meth("h", code=invoke("Lcom/game/deep/Deeper;"))]),
            cls("Lcom/game/deep/Deeper;", methods=[meth("d")]),
            cls("Lcom/game/other/Unrelated;", methods=[meth("u")]),
            cls("Landroidx/core/Lib;", methods=[meth("l")]),
        )

    def gen(self, **kw):
        base = dict(candidates=[], jni_classes=[], manifest_packages=[], app_classes=[], user_entries=[])
        base.update(kw)
        return keep.generate(self.classes, **base)

    def cand(self, name, conf="High"):
        return {"class": name, "package": name.rsplit(".", 1)[0], "confidence": conf, "score": 9}

    def test_class_keep_with_nested_and_no_prefix_collision(self):
        r = self.gen(user_entries=["com.game.ui.Menu"], dep_depth=0)
        self.assertEqual(r["classes"], ["com.game.ui.Menu", "com.game.ui.Menu$Item", "com.game.ui.Menu$Item$Deep"])
        self.assertNotIn("com.game.ui.MenuOther", r["classes"])

    def test_nested_class_pulls_in_its_outer(self):
        r = self.gen(user_entries=["com.game.ui.Menu$Item$Deep"], dep_depth=0)
        self.assertIn("com.game.ui.Menu", r["classes"])
        self.assertIn("com.game.ui.Menu$Item", r["classes"])

    def test_dependency_closure_by_depth(self):
        d0 = self.gen(user_entries=["com.game.ui.Menu"], dep_depth=0)["classes"]
        d1 = self.gen(user_entries=["com.game.ui.Menu"], dep_depth=1)["classes"]
        d2 = self.gen(user_entries=["com.game.ui.Menu"], dep_depth=2)["classes"]
        d3 = self.gen(user_entries=["com.game.ui.Menu"], dep_depth=3)["classes"]
        self.assertNotIn("com.game.core.Engine", d0)
        self.assertIn("com.game.core.Engine", d1)
        self.assertNotIn("com.game.util.Helper", d1)
        self.assertIn("com.game.util.Helper", d2)
        self.assertNotIn("com.game.deep.Deeper", d2)
        self.assertIn("com.game.deep.Deeper", d3)
        self.assertNotIn("com.game.other.Unrelated", d3)

    def test_library_prefixes_are_not_followed(self):
        c = classes_of(cls("Lcom/game/A;", methods=[meth("f", code=invoke("Landroidx/core/Lib;"))]), cls("Landroidx/core/Lib;", methods=[meth("l")]))
        r = keep.generate(c, [], [], [], [], ["com.game.A"], dep_depth=2)
        self.assertEqual(r["classes"], ["com.game.A"])

    def test_package_keep_and_wildcard(self):
        r = self.gen(user_entries=["com.game.core", "com.game.util.*"], dep_depth=0)
        self.assertEqual(r["packages"], ["com.game.core", "com.game.util"])
        self.assertEqual(r["unmatched_user_entries"], [])

    def test_user_entries_merge_with_automatic_never_replace(self):
        auto = self.gen(candidates=[self.cand("com.game.ui.Menu")], manifest_packages=["com.game"], dep_depth=0)
        both = self.gen(candidates=[self.cand("com.game.ui.Menu")], manifest_packages=["com.game"], user_entries=["com.game.other.Unrelated", "com.game.deep"], dep_depth=0)
        self.assertTrue(set(auto["classes"]) <= set(both["classes"]))
        self.assertTrue(set(auto["packages"]) <= set(both["packages"]))
        self.assertIn("com.game.other.Unrelated", both["classes"])
        self.assertIn("com.game.deep", both["packages"])
        self.assertEqual(both["provenance"]["classes"]["com.game.other.Unrelated"], ["user: custom keep"])
        self.assertTrue(any("menu candidate" in w for w in both["provenance"]["classes"]["com.game.ui.Menu"]))

    def test_unknown_user_entries_are_kept_but_flagged(self):
        r = self.gen(user_entries=["com.nope.Missing", "com.nope.pkg", "Lcom/game/ui/Menu;"], dep_depth=0)
        self.assertIn("com.nope.Missing", r["classes"])
        self.assertIn("com.nope.pkg", r["packages"])
        self.assertIn("com.game.ui.Menu", r["classes"])                            # descriptor form accepted
        self.assertEqual(sorted(u["entry"] for u in r["unmatched_user_entries"]), ["com.nope.Missing", "com.nope.pkg"])

    def test_confidence_threshold(self):
        c = [self.cand("com.game.ui.Menu", "High"), self.cand("com.game.core.Engine", "Low")]
        self.assertEqual(self.gen(candidates=c, dep_depth=0, min_conf="Medium")["classes"].count("com.game.core.Engine"), 0)
        self.assertIn("com.game.core.Engine", self.gen(candidates=c, dep_depth=0, min_conf="Low")["classes"])

    def test_jni_classes_only_if_defined_in_dex(self):
        r = self.gen(jni_classes=["com.game.ui.Menu", "com.ghost.Native"], dep_depth=0)
        self.assertIn("com.game.ui.Menu", r["classes"])
        self.assertNotIn("com.ghost.Native", r["classes"])
        self.assertEqual([u["class"] for u in r["unmatched_auto_entries"]], ["com.ghost.Native"])

    def test_multi_dex_classes_are_merged(self):
        a = DexFile(build_dex([cls("Lcom/game/ui/Menu;", methods=[meth("show", code=invoke("Lcom/game/core/Engine;"))])]), "classes.dex").classes()
        b = DexFile(build_dex([cls("Lcom/game/core/Engine;", methods=[meth("run")])]), "classes2.dex").classes()
        allc = {c.name: c for c in a + b}
        r = keep.generate(allc, [], [], [], [], ["com.game.ui.Menu"], dep_depth=1)
        self.assertEqual(r["classes"], ["com.game.core.Engine", "com.game.ui.Menu"])
        self.assertEqual({allc[n].dex_name for n in r["classes"]}, {"classes.dex", "classes2.dex"})

    def test_cap_never_drops_user_or_candidate_entries(self):
        r = self.gen(user_entries=["com.game.ui.Menu"], dep_depth=3, max_classes=2)
        self.assertTrue(r["dependency_truncated"])
        self.assertIn("com.game.ui.Menu", r["classes"])

    def test_parse_user_entries_and_smali_path(self):
        self.assertEqual(keep.parse_user_entries("a.B, c.d\n# comment\n e.F$G # tail\n\n"), ["a.B", "c.d", "e.F$G"])
        self.assertEqual(keep.parse_user_entries(["x.Y", "  ", "#z"]), ["x.Y"])
        self.assertEqual(keep.smali_path("com.x.Foo$Bar"), "com/x/Foo$Bar.smali")


class MenuTests(unittest.TestCase):
    def apk(self, label="base", natives=(), manifest_info=None, layouts=None):
        menu_code_ = menu_code()
        cl = [cls("Lcom/g/MenuActivity;", "Landroid/app/Activity;", [meth("show", code=menu_code_), native("openMenu", "()I")]),
              cls("Lcom/g/HackMenuHelper;", methods=[meth("x")]),                    # name hint only
              cls("Lcom/g/Plain;", methods=[meth("x")])]
        return {"label": label, "classes": DexFile(build_dex(cl)).classes(), "manifest": manifest_info, "layouts": layouts or {}, "native": list(natives)}

    def test_evidence_beats_names(self):
        rep = {"name": "hela.so", "abi": "arm64-v8a", "native_methods": [
            {"class": "com.g.MenuActivity", "method": "openMenu", "confidence": "Confirmed", "how": "exported Java_* symbol"}]}
        out = menu.discover([self.apk(natives=[rep])], "hela.so")
        c = {x["class"]: x for x in out["candidates"]}
        m = c["com.g.MenuActivity"]
        self.assertEqual(m["confidence"], "High")
        self.assertFalse(m["hint_only"])
        kinds = {e["kind"] for e in m["evidence"]}
        self.assertTrue({"jni_binding_confirmed", "loads_native_library", "overlay_api", "native_methods_declared", "ui_superclass"} <= kinds)
        self.assertEqual(m["package"], "com.g")
        self.assertEqual(m["native_libraries"], ["hela.so [arm64-v8a]"])
        self.assertIn("openMenu", m["methods"])
        self.assertEqual(m["source_dex"], {"base": "classes.dex"})
        # the class that only has a suggestive name never reaches High / Medium
        h = c.get("com.g.HackMenuHelper")
        if h:
            self.assertEqual((h["confidence"], h["hint_only"]), ("Low", True))
        self.assertNotIn("com.g.Plain", c)

    def test_without_any_library_the_name_alone_stays_low(self):
        out = menu.discover([self.apk()], "hela.so")
        for c in out["candidates"]:
            if c["class"] == "com.g.HackMenuHelper":
                self.assertEqual(c["confidence"], "Low")
                self.assertTrue(c["hint_only"])

    def test_loadlibrary_requires_the_library_name_constant(self):
        out = menu.discover([self.apk()], "otherlib.so")
        m = next(c for c in out["candidates"] if c["class"] == "com.g.MenuActivity")
        kinds = {e["kind"] for e in m["evidence"]}
        self.assertNotIn("loads_native_library", kinds)
        self.assertIn("loads_native_library_other", kinds)

    def test_unresolved_native_is_listed_not_invented(self):
        rep = {"name": "hela.so", "abi": "x86", "native_methods": [{"class": None, "method": "mystery", "signature": "()V", "confidence": "Strong Evidence", "how": "RegisterNatives table"}]}
        out = menu.discover([self.apk(natives=[rep])], "hela.so")
        self.assertEqual(out["unresolved_native"][0]["method"], "mystery")
        self.assertNotIn(None, [c["class"] for c in out["candidates"]])

    def test_manifest_and_layout_signals(self):
        man = {"package": "com.g", "uses_permissions": ["android.permission.SYSTEM_ALERT_WINDOW"], "application": {"name": None},
               "components": {"activities": [], "services": [{"name": "com.g.Plain", "launcher": False}], "receivers": [], "providers": [], "activity_aliases": []}}
        out = menu.discover([self.apk(manifest_info=man, layouts={"com.g.Plain": ["res/layout/a.xml"]})], "hela.so")
        p = next(c for c in out["candidates"] if c["class"] == "com.g.Plain")
        kinds = {e["kind"] for e in p["evidence"]}
        self.assertTrue({"manifest_component", "layout_custom_view", "overlay_permission_context"} <= kinds)
        self.assertIn(p["confidence"], ("Medium", "Low"))

    def test_tokens_and_arsc(self):
        self.assertTrue({"floating", "menu", "view"} <= menu.tokens("com.x.FloatingMenuView$Inner"))
        self.assertEqual(menu.arsc_strings(b"garbage"), [])


if __name__ == "__main__":
    unittest.main()
