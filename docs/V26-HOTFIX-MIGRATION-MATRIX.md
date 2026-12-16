# GTA V Clean Project V.2.6 HOTFIX — APK Feature Migration Matrix

**Scope:** migrate verified V.2.6 HOTFIX behavior from `launcherV2.apk` into legacy/base `launcher.apk`, preserving package identity and all app-level signature checks. This workstream is separate from Native Engine Source Reconstruction and ROS/XREF extraction.

## Source provenance

| Input | Evidence |
|---|---|
| Legacy/base | `Input_APK/launcher.apk`; decoded workspace artifact `16913035293`, run #25 / `49607100021`, source commit `d32966a` |
| V.2.6 HOTFIX | `Input_APK/launcherV2.apk`; SHA-256 `496cf8444b026ad5d7ff065e629161bedd48fe952ff19991550c969b23e31744`; decoded workspace artifact `16968471776`, run #29 / `49731474249`, source commit `ff1d5d1` |
| Evidence quality | JADX Java and Apktool Smali/resources derived from APKs. Treat as decompiled/recovered evidence, not original source. No feature port has been applied. |

## Verified migration map

| HOTFIX area | V2 evidence | Required dependency set / migration boundary | Status |
|---|---|---|---|
| Add-on skins UI and management | `CleanAddonSkins`; UI labels `MY ADD-ON SKINS`, `MANAGE SKIN LIST`; prefs `clean_auto_peds`, `clean_skins`, `clean_skins_off`; `SkinPage.render()` calls `CleanAddonSkins.extras()` | `CleanAddonSkins`, `SkinPage`, `CleanAddonCars.sync()`, skin preference migration, referenced assets/resources | Java/UI path confirmed; full dependency closure and data compatibility not yet audited |
| Player abilities, bodyguards, animations | `CleanPlayer` contains ability/weapon/wardrobe UI, guard types/weapons and actions; labels `SQUAD OF 4`, `COME HERE`, `DISMISS ALL`; animation table includes legacy named animations plus Party, Use phone, Take photos | `CleanPlayer`, `CleanKit`, `CleanEntities`, `BhaiMenuService`, matching JNI exports in `libcleanmem.so` and game-engine operation handlers | Java feature path confirmed; native runtime behavior not yet validated |
| Entity spawner / trainer actions | `CleanEntities` has entity, wardrobe and player operations; `OP_GUARD=47`; `CleanEntities.Change` declares native `answer/list/places/post/vehicleNow/wardrobeNow` | `CleanEntities`, `CleanSpeedo.ready()`, `CleanEngine`, `libcleanmem.so`, `libclean161.so`, `GTAVNativeActivity` JNI and engine payload | JNI coupling confirmed; camera placement and persistence are native/unverified |
| Speedometer disabled compatibility | `CleanEntities.toggle()` calls `CleanSpeedo.ready()`; `ready()` loads `cleanmem` and invokes native `install()`; only `CleanSpeedo.start()` checks the visible speedometer preference | Preserve native initialization separately from overlay visibility; verify lifecycle/error paths in both old and V2 | Dependency interpretation resolved; startup-crash fix still needs control-flow/runtime comparison |
| DLC cars in Story mode | `CleanDlcList` rewrites `update.rpf/common/data/dlclist.xml`, backs up/restores entries and adapts DLC RPF folder metadata; `CleanModList.apply()` discovers packs and applies story DLC list, pools, add-on cars/peds, packs and game text | `CleanDlcList`, `CleanModList`, `CleanAddonCars`, `CleanAddonSkins`, `CleanPools`, `CleanPacks`, `CleanGameText`, native `libcleanmem`/`libclean161`, startup ordering | Strong Java-level mapping; exact 1.61 game-data compatibility and native pack behavior remain to verify |
| Android 11/12 RAR import | V2 `CleanModFiles` imports Junrar `Archive/RarException/FileHeader`; stages archive as `in.rar`, iterates entries, filters paths, rejects encrypted archives; legacy has no Junrar/extractRar matches; V2 adds 95 Junrar classes | Full `CleanModFiles` transaction, Junrar class closure, Android storage/path handling, cleanup/rollback and archive validation | RAR dependency confirmed; Android 11/12 crash fix mechanism not yet proven |
| Random outfit / skin switching | `CleanAddonSkins.random()` disables random outfit for `player_*`, freemode and registered add-on skins; `SkinPage.apply()` sends `skin <model> rand|def` | `CleanAddonSkins`, `SkinPage`, skin model state and wardrobe/native handling | Partial; empty-pants filtering and overlap fix not yet found |
| Snow transition | V2 menu exposes `weather snow`; `CleanWorld` exposes XMAS weather via entity operation 39 | Check 1.73 game data, weather transition handlers and native engine; do not attribute staged sky/ground timing to Java UI alone | Changelog behavior not yet verified |
| Trainer vehicle cap | `CleanEntities` has configurable `vehicleLimit` (0–40); `afterSpawn()` removes older vehicles only when limit > 0 | Trace trainer vehicle spawn path, preference default, list ownership and deletion semantics | Fixed/default 12-car cap not proven; do not confuse with `CleanModList` default 12 DLC packs |
| Trainer camera placement / entity persistence | `CleanEntities.spawn()` sends native spawn request with category distance values 4/3/7 and operation 1 | Trace native operation handlers in V2 `clean161/cleanmem` and engine payload; compare old behavior | Native-only behavior unresolved |

## Cross-cutting migration constraints

1. **Startup order:** V2 `CleanAppStart.onCreate()` calls `CleanMigrate.run()`, `CleanEngine.init()`, `CleanLanguage.apply()`. Before `NativeActivity` creation it checks `CleanSignature.genuine`, engine stale/redirect, ratio, `CleanModList.apply()`, and `CleanTrainer.beforeGame()`; after creation it calls `CleanTrainer.afterGame()` and `CleanMemory.start()`. Port only after mapping the equivalent legacy lifecycle and preserving ordering.
2. **Native ABI:** legacy JNI owners/libraries use `NSFreeCam/NSGraphics/NSMemory/NSNitro/NSSpeedo` with `libnsmem.so` / `libnsm161.so`; V2 uses `CleanEntities/CleanFreeCam/CleanGraphics/CleanMemory/CleanNitro/CleanPacks/CleanSpeedo` with `libcleanmem.so` / `libclean161.so`. Java-only class copying is not a valid migration. Keep ABI, exported symbol names, engine version mapping and JNI call sites together.
3. **Data migration:** V2 renames `ns_*` data/config namespaces to `clean_*`; `CleanMigrate` is part of the startup path. Determine whether old user settings/save files must be translated before replacing any config names. Do not overwrite user data during migration.
4. **Signature:** do not port, remove, bypass, rename or weaken `CleanSignature` or its verification. The original certificate identity is known, but its private key is not. A locally rebuilt APK cannot be claimed to update the official signed install.
5. **Package identity:** preserve base package identity as requested. Verify manifest, authorities, providers, deep links, app data and signing constraints before producing a test APK.
6. **Evidence discipline:** label each implementation `recovered`, `reconstructed` or `unknown`. A decompiler output is not original source. Do not mark changelog behavior complete without static parity plus an executable test where possible.

## Next implementation gate

Do not start broad file copying. First close three dependency gaps:
- inspect full legacy/V2 startup and trainer call chains plus manifest/resource differences;
- trace V2 native JNI symbols to the six `CleanEntities.Change` methods and `CleanPacks.armNative`, then identify the matching old-base capability or required native replacement;
- resolve the three changelog-specific unknowns: fixed 12 trainer vehicle cap, empty-pants/overlapping wardrobe handling, and staged snow transition.

After that, select one isolated vertical slice with a complete Java + JNI/native + resources + startup/data dependency closure and build a controlled migration patch. Keep `CleanSignature` untouched.

## Follow-up: exact JNI and manifest comparison (2026-12-16)

### JNI surface confirmed

The V2 `keep/jni-symbols.txt` records the following new exports in **both** `libclean161.so` and `libcleanmem.so` (arm64-v8a):

| Java native owner | Methods |
|---|---|
| `CleanEntities` | `answer()`, `list(int[])`, `places(float[])`, `post(int,int,int,int,int,float,float,float,float,float,float,String,String)`, `vehicleNow(int[])`, `wardrobeNow(int[])` |
| `CleanPacks` | `armNative(String,int,int)` |

The legacy `keep/jni-symbols.txt` instead exports the older `NSFreeCam`, `NSGraphics`, `NSMemory`, `NSNitro`, and `NSSpeedo` methods through `libnsmem.so` and `libnsm161.so`; it has no matching `CleanEntities` or `CleanPacks.armNative` entries. The Java declarations and symbol names are confirmed, but the full C/C++ implementations and their engine-side semantics are not yet mapped. These are hard native dependencies, not safe Java-only additions.

### Engine-specific library selection

V2 `CleanEngine.lib("cleanmem")` returns `clean161` when the selected game engine is 1.61, and `cleanmem` for 1.73. The manifest uses `GTAVNativeActivity` with `gtavs` and `GTAVNativeActivity161` with `g161s`. Therefore the migration must preserve the matching 1.61/1.73 native-library pair and activity routing; loading only one clean library is insufficient.

### Manifest delta

The decoded V2 and legacy manifests keep the same package `com.thegwchr.fuzzy`, launcher/game activities, services, permissions, and game-library metadata. The verified application-class change is:
- legacy: `com.thegwchr.fuzzy.NSRefreshHost`
- V2: `com.thegwchr.fuzzy.CleanAppStart`

V2 `CleanAppStart` adds the ordered startup/migration integration recorded above. Do not simply replace the manifest application class without migrating and auditing the lifecycle implementation and its dependencies. No additional permission or component delta was observed in these decoded manifests.

### Migration consequence

### Native library evidence and risk

V2 static ELF report identifies:
- libclean161.so: 42,048 bytes, SHA-256 23c9228cceaa56d8bf6357a95a40ba7871a316745c0a716ab14664e13c1a07ce.
- libcleanmem.so: 42,080 bytes, SHA-256 9f3f82bc53959e506fbe2fe0a77467c072823a015a4b73f359d2524430abfcc0.
- Each is AArch64 ELF DYN, stripped, with 26 dynamic exports and 26 dynamic imports. The only declared shared-library dependencies are libdl.so and libc.so; JNI entry points are exported directly from the clean libraries. Direct comparison artifact 17024905088 verifies the legacy libraries are 18,760 bytes each with 16 JNI exports / 15 imports, while V2 libraries are 42,080 bytes (libcleanmem.so) and 42,048 bytes (libclean161.so) with 26 JNI exports / 26 imports.
- V2 adds six CleanEntities JNI exports (answer/list/places/post/vehicleNow/wardrobeNow), CleanPacks.armNative, and CleanFreeCam.dof/hud/fov; legacy exposes the older NS-prefixed owners instead. Both clean libraries still depend only on libdl.so and libc.so.
- Direct AArch64 disassembly confirms CleanPacks.armNative starts a worker thread, discovers the loaded engine module through dl_iterate_phdr, waits/retries, and changes memory protection through mprotect before calling patch helpers. Each library has its own two target RVAs and checks four instruction words at each target using mask 0x3a000000 / expected 0x28000000: clean161 uses 0x71f9dc and 0x1037cac; cleanmem uses 0x725bfc and 0x103f9d8.

The clean native libraries do not declare a direct DT_NEEDED dependency on libg161.so or libgtav.so; their behavior instead discovers and modifies the loaded engine module at runtime. Run #4 (49851953675, artifact 17023704179) confirms the two CleanPacks patch preconditions match in both legacy and V2 payloads for both engine versions. This is a narrowly scoped static compatibility result for CleanPacks only; it does not verify all CleanEntities/FreeCam/Speedo operations or prove runtime success. Native ELF metadata and Ghidra pseudocode are analysis evidence, not original C/C++ source.

The smallest coherent trainer/player migration is not a Java class copy. It requires `CleanEntities` + `CleanPlayer` + `CleanKit` + trainer/menu integration, both engine-specific `libclean*` libraries, their engine payload compatibility, and the application startup wiring. The old JNI libraries do not supply the new native symbols. Before implementing this slice, inspect the actual native bodies and their imported symbols/call sites, then verify that the V2 clean libraries are compatible with the legacy APK's bundled e161/e173 payloads. That compatibility is not established by matching library names or Build IDs alone.

## Native library comparison gate (added 2026-12-16)

Run #3 (49850156605, artifact 17022989389) correctly checked the e173 targets but incorrectly reused those e173 offsets for e161; its e161 negative result is invalid and superseded. Run #30 (`49741649306`, CleanSourceProject artifact `16983850293`) provides direct V2 engine pseudocode and indexes used to map the corrected addresses: e161 `0x71f9dc` → Ghidra VA `0x81f9dc` (`FUN_0081f9dc`, 728 bytes), and `0x1037cac` → `0x1137cac` (`rage::fwFactoryWithDynamicStore<CVehicleModelInfo,rage::fwArchetype>::AddStorageBlock`, 1,548 bytes); e173 `0x725bfc` → `0x825bfc` (`FUN_00825bfc`, 728 bytes), and `0x103f9d8` → `0x113f9d8` (same qualified AddStorageBlock, 1,548 bytes). Ghidra VA is +0x100000 relative to the raw engine ELF virtual addresses.

Corrected comparison Run #4 (`49851953675`, artifact `17023704179`) confirms both patch sites match for both versions in both APKs: legacy/V2 e161 at `0x71f9dc` and `0x1037cac`, legacy/V2 e173 at `0x725bfc` and `0x103f9d8`. Every 16-byte target window is identical between the legacy and V2 payload for its version, and all eight signature checks pass. Thus the native `CleanPacks.armNative` signature preconditions are statically compatible with the legacy engine payloads for both 1.61 and 1.73. This does not establish runtime success or compatibility of other `CleanEntities`, FreeCam, Speedo, or JNI memory operations. No APK feature code has been ported.
