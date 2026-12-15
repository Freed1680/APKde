# Independently reconstructed NSMemory bridge

Status: reconstructed from static evidence; not yet runtime-validated on Android.

## Evidence used

- libnsmem.so and libnsm161.so expose JNI methods for com.thegwchr.fuzzy.NSMemory.
- Ghidra pseudocode for Java_com_thegwchr_fuzzy_NSMemory_read validates a pointer at engine-base + 0x3fdcbd0 against engine-base + 0x318e220, requires non-null values at +0x3fdcbd8 and +0x3fdcbe8, then returns four consecutive 64-bit values beginning at +0x3fdcbd8.
- Java_com_thegwchr_fuzzy_NSMemory_limit applies positive values to +0x3fdcbd8 and +0x3fdcbe8 after the same sentinel/pointer checks.
- Java_com_thegwchr_fuzzy_NSMemory_purge calls mallopt(-104, 0) and, when that returns zero, mallopt(-101, 0).
- The matching engine payload e161.bin and companion libg161.so share Build ID 40ee2db13beb1504dd8652e743153dff06e46a9d.

## Implementation safeguards

- The adapter refuses to attach to a libg161.so with a different GNU Build ID.
- It verifies ELF PT_LOAD bounds and read/write permissions before accessing fixed offsets.
- It preserves the four observed 64-bit values without assigning unproven semantic names to the auxiliary fields.
- The numeric mallopt operations are preserved, but their semantic names are explicitly unknown.

## Classification

- JNI method names and signatures: recovered from DEX / ELF exports.
- Engine offsets and sentinel relationship: recovered from Ghidra pseudocode.
- C++ implementation: reconstructed, high confidence for the observed read/write flow.
- mallopt option semantics, runtime reachability and behavior on other engine builds: unknown / unverified.

This module is kept separate from the APK's prebuilt native libraries. Do not replace a shipping .so until Android NDK builds and on-device equivalence tests pass.
