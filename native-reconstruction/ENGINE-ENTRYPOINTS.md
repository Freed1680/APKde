# Engine JNI / Android entrypoint map

This map is a recovered cross-version index, not source code. Addresses are ELF virtual addresses reported by Ghidra, not file offsets. The two payloads have matching Build IDs with their companion .so files (see engine-payload-build-ids.tsv).

## Findings

- The e161.bin and e173.bin function indexes contain the same Android entrypoint and 18 Java native exports.
- Every mapped function in this set has the same function size in both builds.
- Every e173.bin address is exactly 0x6220 above the corresponding e161.bin address for this set.
- The Java method descriptors are recovered from the APK's Smali declarations. The native function names and addresses are from the Ghidra indexes.
- This strong structural correspondence supports a shared engine code layout with a fixed image-relative shift for these entrypoints. It does not prove every function in the entire engine has the same delta; verify each pair before applying offsets elsewhere.

Source provenance:
- Primary Ghidra index artifact: AnalysisReport artifact 16796484379 (run 49356896092).
- Supplemental Ghidra export: AnalysisReport artifact 16916446959 (run 49604199348). It contains `e161.bin` and `e173.bin` pseudocode files (15.7 MB and 17.9 MB respectively) plus separate function indexes. The Android entrypoint and JNI rows are present in both indexes and marked `decompile_status=ok`; this confirms successful decompiler output was recorded for those entries, but does not make that output original source.
- Smali declarations: V2 CleanSourceProject artifact 16968471776 (run 49731474249), work/launcherV2/smali/com/thegwchr/fuzzy/GTAVNativeActivity.smali lines 1010-1062.
- Source APK SHA-256: 496cf8444b026ad5d7ff065e629161bedd48fe952ff19991550c969b23e31744.

The listed functions were marked decompile_status=ok in the prior Ghidra function indexes. Their pseudocode must still be reviewed for decompiler artifacts before use.


## V2 payload caveat

The Ghidra indexes listed above were generated from the earlier `launcher.apk` payloads. The later `launcherV2.apk` payloads have the same GNU Build IDs and identical program-header layouts, but are not byte-identical: each executable PT_LOAD segment differs by 26 bytes, in `FUN_0307131c` (e161) and `FUN_030933d4` (e173). The 18 mapped JNI entrypoints are outside those changed ranges, but this map is a structural reference, not a complete V2 decompilation. Run #30 is the authoritative direct V2 Ghidra analysis.
