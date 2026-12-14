# Analyze Single APK (REA)

Use **Actions → Analyze Single APK (REA) → Run workflow**. Upload one `.apk` to
`input/analyze/`, or attach it to a Release and provide `release_tag`.

This adds a true single-input path while leaving the existing two-input **Analyze**
workflow unchanged. It combines APKde's DEX/JNI/menu/keep analysis with REA's
capability/provider inventory, static Android package inspection, full class-name
inventory, JNI binding evidence and Apktool resource decoding. REA build or provider failures are recorded
and do not block APKde's own decode/build path. The editable project is a full
Apktool decode; optional JADX Java is a separate reading aid. The existing
trainer-menu template and build scripts are included.

For split bundles, analysis uses the prepared merged view where appropriate,
while the editable project is decoded from the original base APK. The exported
project is explicitly a base-APK project, not a complete Gradle reconstruction
of every split.

## Private repository export

To publish each result to a new private repository, add an Actions secret named
`EXPORT_GITHUB_TOKEN`. It must be authorized to create private repositories
under the same owner and push repository contents (a classic token with `repo`
scope is one supported option). Never put the token in workflow inputs or source.
Without the secret, the workflow still uploads the project ZIP and reports that
publishing was skipped.

## REA scope and limitations

The workflow fetches the complete upstream REA `rea-agents-6.9.0` source at run time and builds it with Node 24.22.1; the incomplete source snapshot in the repository is not used for the runtime build. This workflow invokes REA's static Android providers only.
ADB/device operations, Frida/runtime instrumentation, and interactive
Ghidra/Hopper/IDA sessions require an explicitly supplied device or provider and
are not silently run in hosted CI. Static Java is derived and cannot guarantee
recovery of original source. The build gate tests the decoded Apktool project,
not a reconstructed original Gradle project.
