# Native recovery status

**Source repository:** https://github.com/Freed1680/Native-Engine-source

APKde retains analysis evidence and recovery status. Reconstructed C++ source, headers, CMake and tests are maintained in the separate Native-Engine-source repository.

The status and evidence below describe the original V2 recovery work. The latest launcher.V3.0 analysis is documented in the final continuation update in the root HANDOFF.txt and its Run #33 artifacts. Do not assume V2 reconstructed JNI declarations or behavior are verified for V3.0 without checking V3.0 Smali and payload indexes.

## Original APK signing identity (2026-12-16)

- Verified the exact release asset `Input_APK/launcherV2.apk` with workflow run `49817007145`, artifact `OriginalApkCertificate` (`17009708591`).
- Source SHA-256 matched the analysis input exactly: `496cf8444b026ad5d7ff065e629161bedd48fe952ff19991550c969b23e31744`.
- Signature verification passed using APK Signature Scheme v2. Signer subject: `CN=Clean Project`.
- Signer certificate SHA-256: `5fbfc74e536ee496606d509464684554e74dd7ab4dfaed53724021ad4667bef0`. This exactly matches the fingerprint expected by the V2 `CleanSignature` verifier.
- This proves signer identity, not possession of the private key.

## Evidence classification

### Recovered
- Original ELF payloads `assets/engine/e161.bin` and `e173.bin`.
- Exact GNU Build ID relationships: e161.bin ↔ libg161.so (`40ee2db13beb1504dd8652e743153dff06e46a9d`); e173.bin ↔ libgtav.so (`46cdde8e7217738c7749f76a787b5c74c9f4ef25`).
- ELF headers, program headers, dynamic metadata, strings, DEX declarations, JNI exports and RegisterNatives evidence where present.
- Java/Smali declarations and call sites recovered from DEX/Apktool output.

### Reconstructed
- Ghidra function indexes and decompiler pseudocode for engine payloads. These are analysis output, not original C/C++ source.
- Evidence-based C++ modules formerly stored in this APKde directory are now maintained in Native-Engine-source. They remain isolated and are not linked into the shipping APK.

### Unknown / not recovered
- Original engine source tree, comments, build system and complete C++ class/type definitions.
- Exact semantics for auto-named functions, unresolved indirect calls and incomplete decompilations.
- Runtime-only loading, thread behavior, JNI reachability and device-specific behavior until observed.

## Recovered engine entrypoints

See `ENGINE-ENTRYPOINTS.md` and `engine-jni-map.tsv`. The documented 18-entry JNI group and 0x6220 V2 address delta are limited to that mapped group; do not extrapolate globally.

## Native payload recovery policy

1. Analyze e161.bin and e173.bin directly; matching .so wrappers are not substitutes for their code-bearing ELF payloads.
2. Require exact Build ID matching before applying version-specific offsets.
3. Preserve full function indexes, including deferred, failed and no-body statuses.
4. Resume Ghidra exports from cached projects; do not overwrite already exported functions.
5. Compare e161/e173 functions using instruction, call graph, string and data-reference evidence.
6. Never label Ghidra pseudocode as recovered original source.
7. Keep C/C++ as the conservative JNI/NDK ABI integration baseline; introduce Rust only for independently evidenced modules with stable C ABI boundaries.
8. Do not replace prebuilt engine libraries or modify the shipping APK until ABI compatibility and on-device behavior are verified.

## Confidence labels
- High: direct DEX/ELF metadata, exact Build ID, call-site or cross-reference evidence.
- Medium: multiple independent static signals with some unresolved flow.
- Low: inference from names, strings or similarity only; retain as hypothesis.

## Build and runtime boundary
Historical validation: host tests passed in Tests run #222 (`49812025336`); the C++ helper and Android AAsset adapter compiled for arm64-v8a in Native Reconstruction run #13 (`49812025116`). These are isolated-module tests and compile checks only, not full engine replacement or on-device runtime verification.

Current C++ sources and tests: https://github.com/Freed1680/Native-Engine-source
