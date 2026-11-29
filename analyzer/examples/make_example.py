"""Regenerates examples/fixture-analysis/ from the SYNTHETIC two-APK scenario used by the tests.
These files show the report formats only: they were NOT produced from real APKs.
usage: cd analyzer && python3 examples/make_example.py"""
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tests"))
sys.path.insert(0, os.path.join(HERE, ".."))
from helpers import scenario, tmpdir          # noqa: E402
from apkanalyzer.analyze import run_analysis  # noqa: E402

t = tmpdir()
p = scenario(t)
out = os.path.join(HERE, "fixture-analysis")
shutil.rmtree(out, ignore_errors=True)
run_analysis(p["base"], p["other"], out, custom_keep="com.example.game.menu")
os.remove(os.path.join(out, "analyzer.log"))        # holds temp paths of this machine
with open(os.path.join(out, "README-FIXTURE.txt"), "w") as f:
    f.write("SYNTHETIC EXAMPLE. Produced from two tiny hand-built APKs (tests/helpers.py scenario) plus a real x86-64 test\n"
            "library compiled with gcc. It is NOT the analysis of any real APK and says nothing about your files.\n")
print("written", out)
