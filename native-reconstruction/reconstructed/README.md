# Independently reconstructed NSMemory bridge

Status: reconstructed from static evidence; not yet runtime-validated on Android.

## Evidence used

Two version-specific implementations of the same Java NSMemory API were recovered:

- libnsm161.so locates libg161.so. Its Build ID is 40ee2db13beb1504dd8652e743153dff06e46a9d. The sentinel is at engine-base + 0x3fdcbd0 and must equal engine-base + 0x318e220. The two limit slots are +0x3fdcbd8 and +0x3fdcbe8.
- libnsmem.so locates libgtav.so. Its Build ID is 46cdde8e7217738c7749f76a787b5c74c9f4ef25. The sentinel is at engine-base + 0x4012090 and must equal engine-base + 0x31b0378. The two limit slots are +0x4012098 and +0x40120a8.
- Both implementations return four consecutive 64-bit values beginning at the world limit slot and write positive values to the world and graphics limit slots.
- Both call mallopt(-104, 0), then mallopt(-101, 0) only when the first call returns zero.

## Implementation safeguards

- The adapter selects a profile only when both the engine SONAME and exact GNU Build ID match.
- It verifies ELF PT_LOAD bounds and read/write permissions before accessing fixed offsets.
- It preserves the four observed 64-bit values without assigning unproven semantic names to the auxiliary fields.
- Numeric mallopt operations are preserved, but their semantic names are explicitly unknown.

## Classification

- JNI method names and signatures: recovered from DEX / ELF exports.
- Engine offsets and sentinel relationships: recovered from Ghidra pseudocode.
- C++ implementation: reconstructed, high confidence for the observed read/write flow.
- mallopt option semantics, runtime reachability and behavior on other engine builds: unknown / unverified.

This module is kept separate from the APK's prebuilt native libraries. Do not replace a shipping .so until Android NDK builds and on-device equivalence tests pass.
