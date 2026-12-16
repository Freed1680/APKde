# Native Engine Source Reconstruction

This is a conservative C++ / Android NDK reconstruction workspace. It is not a replacement engine yet.

## Architecture boundary

- C++ / JNI / Android NDK: ABI-facing declarations and future Android integration.
- Rust: not introduced yet; add only for a separately evidenced module with a stable C ABI and independent tests.
- Original engine payloads remain the runtime reference. This workspace does not replace prebuilt libraries.
- Unknown behavior remains unimplemented. No placeholder handler is presented as working engine code.

## Current deliverable

include/gtav_jni_contract.hpp declares all 18 static native methods of com.thegwchr.fuzzy.GTAVNativeActivity using exact descriptors recovered from the V2 APK Smali. tests/gtav_jni_abi_test.cpp checks the declaration types at compile time. reconstructed/GTAVNativeActivityNoopHandlers.cpp implements two methods whose bodies are no-op in both Build ID-matched engine payloads; the other 16 remain declarations only. reconstructed/AndroidEngineBootstrap.cpp isolates the verified directory/environment/shader-seed setup from gtavAndroidEngineMain; AndroidAssetProvider.cpp adapts APK streaming assets.

The reconstructed handler object is compiled for host tests and Android NDK validation, but is not linked into the shipping APK or substituted for the original engine.

## Evidence mapping

engine-jni-map.tsv is the authoritative per-version mapping:

- e161.bin and e173.bin contain the same 18 JNI export names.
- Every mapped entry has matching function size in both payloads.
- For this mapped group, each e173.bin virtual address is e161.bin + 0x6220.
- ELF virtual addresses are not file offsets.
- Java descriptors come from Smali; native symbol names and addresses come from Ghidra function indexes.
- Do not apply the 0x6220 delta globally without pairwise evidence.

## Status

| Area | Status | Evidence / limitation |
|---|---|---|
| 18 GTAVNativeActivity JNI names and descriptors | RECOVERED | Exact Smali declarations and matching exported ELF symbols |
| e161/e173 address and size pairs | RECOVERED | Ghidra indexes; matching sizes and fixed delta for this mapped group |
| JNI declaration header | RECONSTRUCTED | Authored declarations match recovered descriptors |
| JNI handler behavior | PARTIAL | Two high-confidence no-op handlers reconstructed; remaining 16 still unknown |
| Android path/shader bootstrap | PARTIAL | Evidence-backed helper host-tested and NDK-compiled; not linked into game |
| ANativeActivity lifecycle replacement | UNKNOWN | Entrypoint is mapped; lifecycle behavior is not reconstructed or runtime-tested |
| Full game engine | UNKNOWN | Direct V2 pseudocode covers ~41k functions per payload, but most are not semantically reconstructed or integrated |
| Rust modules | NOT STARTED | No independently verified module yet justifies a Rust/C ABI boundary |

## Build verification

The Native Reconstruction ABI / NDK Build workflow compiles the declaration contract, no-op JNI handlers, Android bootstrap helper, and Android AAsset adapter for arm64-v8a using a pinned Android NDK. Tests run #222 and NDK run #13 passed. The bootstrap helper also has host tests for directory creation, environment-variable semantics, asset streaming, same-size seed handling and failure paths. This verifies isolated module compilation/tests only; nothing is linked into a shared game engine or APK, and runtime compatibility is not proven.

Local build:

    cmake -S native-reconstruction -B build/native-arm64 \
      -DCMAKE_TOOLCHAIN_FILE="$ANDROID_NDK_HOME/build/cmake/android.toolchain.cmake" \
      -DANDROID_ABI=arm64-v8a -DANDROID_PLATFORM=android-23
    cmake --build build/native-arm64 --parallel 2

## Evidence provenance

- Source APK SHA-256: 496cf8444b026ad5d7ff065e629161bedd48fe952ff19991550c969b23e31744
- JNI declarations: V2 CleanSourceProject artifact 16968471776, work/launcherV2/smali/com/thegwchr/fuzzy/GTAVNativeActivity.smali lines 1010-1062.
- Primary direct V2 Ghidra pseudocode and indexes: CleanSourceProject artifact 17006176743 (Repackage run 49809672448; source Analyze Single APK run 49741649306).
- Legacy launcher.apk Ghidra exports are comparison-only; direct V2 indexes are now authoritative. The e161/e173 JNI map is in engine-jni-map.tsv.
- Source of truth and recovery policy: RECOVERY-STATUS.md.

Ghidra pseudocode is never labelled original source. Every future module must identify exact evidence, confidence, tests and per-version function mapping.


## Reconstructed JNI behavior

Two JNI handlers are now implemented from matching e161/e173 Ghidra pseudocode and verified V2 Smali descriptors:

- `nativeSetDisplayRefreshRate(float)`: no-op in both payload builds.
- `nativeSetTextInputVisible(boolean)`: no-op in both payload builds.

The implementations are isolated in `reconstructed/GTAVNativeActivityNoopHandlers.cpp`, compiled by the host tests and Android NDK workflow, but are not linked into or substituted for the shipping engine. The other 16 JNI handlers remain declarations until their behavior is reconstructed and tested.
