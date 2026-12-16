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
