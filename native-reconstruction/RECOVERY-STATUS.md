# Native recovery status

Source of truth: latest original launcherV2.apk in Freed1680/APKde; launcher.apk is legacy/reference only.
APK SHA-256: 496cf8444b026ad5d7ff065e629161bedd48fe952ff19991550c969b23e31744.

## Original APK signing identity (2026-12-16)

- Verified the exact release asset `Input_APK/launcherV2.apk` with workflow run `49817007145`, artifact `OriginalApkCertificate` (`17009708591`).
- Source SHA-256 matched the analysis input exactly: `496cf8444b026ad5d7ff065e629161bedd48fe952ff19991550c969b23e31744`.
- Signature verification passed using APK Signature Scheme v2. Signer subject: `CN=Clean Project`.
- Signer certificate SHA-256: `5fbfc74e536ee496606d509464684554e74dd7ab4dfaed53724021ad4667bef0`. This exactly matches the fingerprint expected by the V2 `CleanSignature` verifier.
- The certificate expires 2054-04-25. This proves the original APK signer identity and the verifier fingerprint agree. It does **not** provide the private signing key. No original private key has been located; debug-signed reconstructed APKs therefore cannot be treated as installable updates over the official APK.

## Evidence classification

### Recovered

- Original ELF payloads assets/engine/e161.bin and assets/engine/e173.bin from the APK.
- Exact GNU Build ID relationships:
  - e161.bin ↔ libg161.so: 40ee2db13beb1504dd8652e743153dff06e46a9d.
  - e173.bin ↔ libgtav.so: 46cdde8e7217738c7749f76a787b5c74c9f4ef25.
- ELF headers, program headers, dynamic metadata, strings, DEX declarations, JNI exports and RegisterNatives evidence where present.
- Java/Smali declarations and call sites recovered from DEX/Apktool output.

### Reconstructed

- Ghidra function indexes and decompiler pseudocode for the two engine payloads. These are analysis output, not original C/C++ source.
- NSMemoryBridge.cpp and ns_memory_layout.hpp: independently authored C++ reconstruction of the observed NSMemory read/limit/purge behavior. Build-ID-gated, bounds-checked and not integrated into the shipping APK.
- Any future C++/Rust modules authored from verified call sites and behavior must be recorded here with source evidence, assumptions, confidence and tests.

### Unknown / not recovered

- The original source tree, original comments, original build system and original C++ class/type definitions for the game engine.
- Exact semantics for functions that remain auto-named, unresolved indirect calls and incomplete decompilations.
- Runtime-only loading, thread behavior, JNI reachability and behavior on devices/OS versions until observed.
- Semantic names for numeric mallopt options -104 and -101.

## Recovered engine entrypoints

The prior Ghidra indexes contain 18 Java native exports from GTAVNativeActivity, plus gtavAndroidEngineMain and ANativeActivity_onCreate. Their corresponding e161/e173 functions have identical sizes and a consistent ELF virtual-address delta of 0x6220 in this mapped group. Exact signatures are taken from Smali, while addresses/sizes are taken from the Ghidra indexes. See ENGINE-ENTRYPOINTS.md and engine-jni-map.tsv. This is strong cross-version structural evidence, not proof that the whole engine shares one global relocation delta.

## Native payload recovery policy

1. Analyze e161.bin and e173.bin directly; the matching .so wrappers are not substitutes for their code-bearing ELF payloads.
2. Require exact Build ID matching before applying version-specific offsets or correlating wrapper code to payload code.
3. Preserve the full function index, including deferred/failed/no-body statuses.
4. Resume Ghidra exports from cached projects. Do not overwrite already exported functions; retry only deferred/failed entries.
5. Compare corresponding functions across e161/e173 by normalized instruction/structure evidence, call graph, strings and data references before assigning common semantic names.
6. Never translate pseudocode mechanically and label it recovered source.
7. Keep C/C++ as the conservative JNI/NDK ABI integration baseline. Introduce Rust only for independently reconstructed modules with stable C ABI boundaries and testable behavior.
8. Do not replace prebuilt engine libraries or modify the shipping APK until ABI compatibility and on-device behavior are verified.

## Confidence labels

- High: directly supported by DEX/ELF metadata, exact Build ID, direct call-site or cross-reference evidence.
- Medium: supported by multiple independent static signals, but some control/data flow is unresolved.
- Low: inferred from names, strings, nearby code or similarity only. Must remain explicitly marked as a hypothesis.

## Additional reconstructed JNI handlers (2026-12-16)

- `GTAVNativeActivity.nativeSetDisplayRefreshRate(float)` and `nativeSetTextInputVisible(boolean)` have a four-byte return-only body in both e161.bin and e173.bin Ghidra output. Their V2 Smali descriptors are `(F)V` and `(Z)V`. Direct byte comparison between Run #28 and Run #29 payloads confirms the four instruction bytes are identical in both versions: `4a0540f9` for `nativeSetDisplayRefreshRate` and `68003837` for `nativeSetTextInputVisible`.
- Implementations are in `reconstructed/GTAVNativeActivityNoopHandlers.cpp`. Confidence: high for the observed no-op behavior in these exact Build ID-matched payloads. These are reconstructed C++ implementations, not original source, and are not linked into the shipping APK.


## Exact V2 payload identity (2026-12-16)

The launcherV2 payloads share GNU Build IDs with the earlier launcher.apk payloads, but they are **not byte-identical**. Direct comparison of the Run #28 ModifiedProject (launcher.apk) and Run #29 ModifiedProject (launcherV2.apk) shows:

| Payload | Earlier launcher.apk SHA-256 | launcherV2.apk SHA-256 | GNU Build ID |
|---|---|---|---|
| e161.bin | a7fce82dd9c89a9f38b8dd86ea4fc6d7a84471bd56001367dbc5639aa43a46db | 5642793b0f6c9e254afa35a528b038c6ace5f878e6f29f07a43f3921694899e0 | 40ee2db13beb1504dd8652e743153dff06e46a9d |
| e173.bin | ca0aedc70d0de424fc232fa64da4d80ca824526a1e75ec3733b05f610b774e35 | 84aba54f079ea7bc8d1412a2df488c09f92572ae052da96df099936ef2afb1f6 | 46cdde8e7217738c7749f76a787b5c74c9f4ef25 |

Program-header layouts and load-segment sizes match. The executable PT_LOAD segment differs by 26 bytes in each payload. Those changes fall inside the 336-byte functions `FUN_0307131c` (e161) and `FUN_030933d4` (e173). e161 also has 13 changed bytes in its read-only PT_LOAD segment. Therefore Build ID equality alone is not sufficient to treat prior pseudocode as an exact V2 decompilation. The earlier Ghidra report remains useful reference material, but Run #30 must analyze launcherV2 directly; the strict repackage workflow now verifies both Build IDs and exact V2 payload SHA-256 values.


## Android engine startup bootstrap reconstruction (2026-12-16)

- Direct V2 Ghidra output identifies `gtavAndroidEngineMain` at e161 ELF VA `0x007e3e44` (5,148 bytes) and e173 VA `0x007ea064` (same size). The function pseudocode shows Android path and shader-cache initialization before the remaining RAGE startup logic.
- Reconstructed helper files:
  - `include/android_engine_bootstrap.hpp`
  - `reconstructed/AndroidEngineBootstrap.cpp`
  - `reconstructed/AndroidAssetProvider.cpp`
  - `tests/android_engine_bootstrap_test.cpp`
- Observed operations captured by the helper: ensure game/user directories with mode 0775; set `GTAV_SAVE_DIR`; create `<user-data>/shader-cache`; set `GTAV_VULKAN_CACHE_PATH` only if absent; stream APK asset `pipeline-seed.list` to `grcore-pipelines.bin.list.seed` in 64 KiB chunks via a `.tmp` file and rename; skip the copy when an existing seed file has the same length.
- Confidence: high for the listed operations because they are explicit in the V2 pseudocode. The helper is deliberately narrower and safer than the original full function (it returns on invalid directory setup), and it does not reproduce log redirection, benchmark parsing, argv construction, or proprietary RAGE initialization.
- Host tests passed in Tests run #222 (id 49812025336). The C++ helper and Android AAsset adapter compiled for arm64-v8a with NDK 27.2.12479018 in Native Reconstruction run #13 (id 49812025116). This is host/compile validation only; the helper is isolated from the shipping engine, is not linked into the APK, and has not been runtime-tested on a device.
- Direct V2 JNI extraction is verified: workflow run `49814329772`, artifact `17007876128`, recovered 27/27 selected entrypoints for both e161 and e173. The first attempts matched 0/27 because the Ghidra header regex was over-escaped; after correcting it, coverage was complete. Pseudocode shows `nativeJoinGamer` and `nativeInviteGamer` only copy the incoming Java `long` handle into version-specific globals; `nativeInOnlineSession` returns a one-bit global state; `nativeOverlayClosed` clears a global overlay state; `nativeBatteryStats` stores two float bit-patterns plus a boolean and sets a validity flag. `nativeCrashRelay` installs POSIX signal handlers on its first call and records two integer arguments. These behaviors are consistent across e161/e173, with different global addresses. This is decompiler evidence, not original source; preserve version-specific globals and do not infer that the gamer-handle setters themselves initiate online-session operations.
