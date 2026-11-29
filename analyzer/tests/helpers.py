"""Shared fixture construction for the tests."""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

from axmlbuilder import build_zip, layout, manifest          # noqa: E402
from dexbuilder import Code, build_dex                        # noqa: E402

HELA_C = r'''
typedef struct JNINativeInterface_ { void *slots[235]; } JNINativeInterface;
typedef const JNINativeInterface *JNIEnv;
typedef struct { const char *name; const char *signature; void *fnPtr; } JNINativeMethod;
int Java_com_example_game_MenuActivity_openMenu(JNIEnv *env, void *thiz) { return 1; }
int Java_com_example_game_Native_1Util_do_1it__I(JNIEnv *env, void *thiz, int a) { return a + 1; }
%(extra)s
static void nat_init(JNIEnv *env, void *t) {}
static int nat_add(JNIEnv *env, void *t, int x) { return x + 1; }
static JNINativeMethod methods[] = { {"nativeInit", "()V", (void *)nat_init}, {"nativeAdd", "(I)I", (void *)nat_add} };
int JNI_OnLoad(JNIEnv *env, void *reserved) {
    void *cls = ((void *(*)(JNIEnv *, const char *))(*env)->slots[6])(env, "com/example/game/FloatMenu");
    ((int (*)(JNIEnv *, void *, const JNINativeMethod *, int))(*env)->slots[215])(env, cls, methods, 2);
    return 0x10006;
}
'''


def have_gcc():
    return shutil.which("gcc") is not None


def build_hela(dirpath, name="libhela.so", extra="", strip=False):
    """Compile a real x86-64 JNI test library with gcc.  Returns bytes."""
    c = os.path.join(dirpath, name + ".c")
    out = os.path.join(dirpath, name)
    with open(c, "w") as f:
        f.write(HELA_C % {"extra": extra})
    subprocess.run(["gcc", "-shared", "-fPIC", "-O1", "-o", out, c], check=True, capture_output=True)
    if strip:
        subprocess.run(["strip", "-s", out], check=True)
    with open(out, "rb") as f:
        return f.read()


def cls(name, super_="Ljava/lang/Object;", methods=(), fields=(), access=1, interfaces=()):
    return {"name": name, "super": super_, "access": access, "methods": list(methods), "fields": list(fields),
            "interfaces": list(interfaces), "source": name.rsplit("/", 1)[-1].rstrip(";") + ".java"}


def meth(name, proto="()V", access=1, code="void"):
    c = None
    if code == "void":
        c = Code().return_void()
    elif isinstance(code, Code):
        c = code
    return {"name": name, "proto": proto, "access": access, "code": c}


def native(name, proto="()V"):
    return {"name": name, "proto": proto, "access": 0x101, "code": None}


def menu_code():
    c = Code(registers=4, ins=1, outs=3)
    c.const_string(0, "hela")
    c.invoke_static("Ljava/lang/System;", "loadLibrary", "(Ljava/lang/String;)V", [0])
    c.invoke_virtual("Landroid/view/WindowManager;", "addView", "(Landroid/view/View;Landroid/view/ViewGroup$LayoutParams;)V", [1, 2, 3])
    c.return_void()
    return c


def scenario(tmp, gcc=True):
    """Two APKs: base (Classic) and other (PG: adds a menu).  Returns dict of paths and the lib bytes."""
    base_dex = build_dex([
        cls("Lcom/example/game/MainActivity;", "Landroid/app/Activity;",
            [meth("onCreate", "(Landroid/os/Bundle;)V", code=Code(2, 2, 1).invoke_static("Lcom/example/game/Util;", "init", "()V").return_void())]),
        cls("Lcom/example/game/Util;", methods=[meth("init"), meth("helper", "(I)I", code=Code().const4(0, 1).return_void())]),
        cls("Lcom/example/game/Native_Util;", methods=[native("do_it", "(I)I")]),
        cls("Lcom/lib/Third;", methods=[meth("x")]),
    ])
    other_dex1 = build_dex([
        cls("Lcom/example/game/MainActivity;", "Landroid/app/Activity;",
            [meth("onCreate", "(Landroid/os/Bundle;)V", code=Code(2, 2, 1).invoke_static("Lcom/example/game/Util;", "init", "()V")
                  .invoke_static("Lcom/example/game/MenuActivity;", "show", "()V").return_void())]),     # changed method
        cls("Lcom/example/game/Util;", methods=[meth("init"), meth("helper", "(I)I", code=Code().const4(0, 1).return_void())]),
        cls("Lcom/example/game/Native_Util;", methods=[native("do_it", "(I)I")]),
    ])
    other_dex2 = build_dex([
        cls("Lcom/example/game/MenuActivity;", "Landroid/app/Activity;",
            [meth("show", "()V", access=9, code=menu_code()), native("openMenu", "()I")]),
        cls("Lcom/example/game/FloatMenu;", "Landroid/widget/FrameLayout;",
            [native("nativeInit"), native("nativeAdd", "(I)I"), meth("helperUi", "()V")]),
        cls("Lcom/example/game/menu/Theme;", methods=[meth("color", "()I")]),
        cls("Lcom/example/game/FloatMenu$Item;", methods=[meth("title", "()V")]),
    ])
    pkg = "com.example.game"
    man_a = manifest(pkg, activities=[".MainActivity"], launcher=".MainActivity", permissions=["android.permission.INTERNET"])
    man_b = manifest(pkg, activities=[".MainActivity", ".MenuActivity"], services=[".FloatService"], launcher=".MainActivity",
                     permissions=["android.permission.INTERNET", "android.permission.SYSTEM_ALERT_WINDOW"])
    lay = layout(("com.example.game.FloatMenu", None), ("TextView", "Mod Menu"))
    paths = {}
    libdir = os.path.join(tmp, "libs")
    os.makedirs(libdir, exist_ok=True)
    libs_a, libs_b = {}, {}
    if gcc and have_gcc():
        libs_a = {"lib/x86_64/hela.so": build_hela(libdir, "libhela_a.so", strip=True)}
        libs_b = {"lib/x86_64/hela.so": build_hela(libdir, "libhela_b.so",
                                                    extra="int Java_com_example_game_Extra_added(JNIEnv *e, void *t){return 7;}")}
    a = {"AndroidManifest.xml": man_a, "classes.dex": base_dex, "assets/cfg.json": b'{"v":1}', "res/raw/same.bin": b"same",
         "META-INF/CERT.RSA": b"A"}
    a.update(libs_a)
    b = {"AndroidManifest.xml": man_b, "classes.dex": other_dex1, "classes2.dex": other_dex2, "assets/cfg.json": b'{"v":2}',
         "res/raw/same.bin": b"same", "META-INF/CERT.RSA": b"B", "res/layout/float_menu.xml": lay}
    b.update(libs_b)
    paths["base"] = build_zip(os.path.join(tmp, "base.apk"), a)
    paths["other"] = build_zip(os.path.join(tmp, "other.apk"), b)
    return paths


def tmpdir():
    return tempfile.mkdtemp(prefix="apkt_")


def put(path, data, mode="wb"):
    with open(path, mode) as f:
        f.write(data)
    return path


def get(path, mode="rb"):
    with open(path, mode) as f:
        return f.read()
