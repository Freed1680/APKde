# Engine JNI / Android entrypoint map

This map is a recovered cross-version index, not source code. Addresses are ELF virtual addresses reported by Ghidra, not file offsets. The two payloads have matching Build IDs with their companion .so files (see engine-payload-build-ids.tsv).

## Findings

- The e161.bin and e173.bin function indexes contain the same Android entrypoint and 18 Java native exports.
- Every mapped function in this set has the same function size in both builds.
- Every e173.bin address is exactly 0x6220 above the corresponding e161.bin address for this set.
- The Java method descriptors are recovered from the APK's Smali declarations. The native function names and addresses are from the Ghidra indexes.
- This strong structural correspondence supports a shared engine code layout with a fixed image-relative shift for these entrypoints. It does not prove every function in the entire engine has the same delta; verify each pair before applying offsets elsewhere.

Source provenance:
- Primary direct V2 Ghidra export: CleanSourceProject artifact 17006176743 (Repackage run 49809672448; source Analyze Single APK run 49741649306). It contains direct V2 e161/e173 pseudocode and indexes.
- Earlier Ghidra artifacts from launcher.apk remain legacy/reference data only. Do not treat them as the primary V2 pseudocode.
- Smali declarations: V2 CleanSourceProject artifact 16968471776 (run 49731474249), work/launcherV2/smali/com/thegwchr/fuzzy/GTAVNativeActivity.smali lines 1010-1062.
- Source APK SHA-256: 496cf8444b026ad5d7ff065e629161bedd48fe952ff19991550c969b23e31744.

Direct launcherV2 Ghidra indexes and pseudocode are now included in CleanSourceProject artifact 17006176743 (Repackage run 49809672448, source Analyze Single APK run 49741649306). The 20 mapped engine/JNI entrypoints were checked in the direct V2 e161/e173 indexes and are marked decompile_status=ok. Their pseudocode must still be reviewed for decompiler artifacts before use.


## V2 payload caveat

The V2 indexes and pseudocode in artifact 17006176743 were generated directly from `launcherV2.apk`. The legacy `launcher.apk` exports are retained only for comparison. The payloads share GNU Build IDs and program-header layouts, but are not byte-identical: each executable PT_LOAD segment differs by 26 bytes, in `FUN_0307131c` (e161) and `FUN_030933d4` (e173).
