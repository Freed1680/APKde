# Native Engine analysis workspace

This directory is retained in APKde for **analysis evidence and recovery status only**.

## Source moved

The reconstructed C++ implementation files, headers, tests and CMake build definition have been moved to the dedicated private repository:

https://github.com/Freed1680/Native-Engine-source

Do not add reconstructed implementation source or source-build workflows back into APKde.

## What remains here

- `RECOVERY-STATUS.md`: evidence classification, recovery policy and current limitations.
- `ENGINE-ENTRYPOINTS.md`: recovered native entrypoint evidence.
- `engine-jni-map.tsv`: version-specific JNI / ELF mapping.

Original APK inputs, Ghidra tooling, generated pseudocode, analysis reports and GitHub Actions remain in APKde. Ghidra pseudocode is analysis output, not original C/C++ source and not directly compilable as-is.
