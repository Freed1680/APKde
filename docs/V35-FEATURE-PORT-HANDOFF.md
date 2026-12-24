# GTA V CLEAN PROJECT v3.5 — Feature Port Handoff

วันที่จัดทำ: 2026-12-24  
แหล่งข้อมูลหลัก: `Freed1680/APKde`, Analyze Single APK Run #36  
ขอบเขต: **ฟีเจอร์และการแก้ไขตาม changelog ที่ผู้ใช้ส่งมาเท่านั้น**  
ผู้รับช่วง: AI อีกตัวที่ได้รับมอบหมายให้พอร์ต  
สถานะผู้จัดทำเอกสารนี้: วิเคราะห์และเตรียม handoff แล้ว — **ไม่ได้ทำ port**

## 1. Source identity และสถานะหลักฐาน

- Input: `Input_APK/launcherV3.5.apk`
- SHA-256: `b558483310daecee033e68d5a88bceaf2da279eb722233536315d64c2deca22d`
- APK bytes: 76,375,780
- Package/application ID: `com.thegwchr.clean`
- Manifest version: `versionCode=2`, `versionName=1.73.0`
- minSdk 30, targetSdk 36, ABI ที่พบ: `arm64-v8a`
- DEX: 5 files, 1,302 classes, 6,603 methods
- Run #36: [Analyze Single APK (REA)](https://github.com/Freed1680/APKde/actions/runs/51589266500) — completed/success.
- Primary source artifact: [CleanSourceProject — artifact 17778607925](https://github.com/Freed1680/APKde/actions/runs/51589266500/artifacts/17778607925) (159.5 MB; expires 2027-01-07).
- Secondary report: [AnalysisReport — artifact 17778892201](https://github.com/Freed1680/APKde/actions/runs/51589266500/artifacts/17778892201) (56.4 MB; expires 2027-01-07).

### Source hierarchy and limitations

1. **Use the full Apktool Smali tree as the authoritative editable representation**: `work/launcherV3.5/smali/`, `smali_classes2/` through `smali_classes5/`. Keep the original DEX folder boundaries; do not merge the folders.
2. JADX produced 310 Java navigation files in the CleanSourceProject, but the Analyze log records `JADX_EXIT=3` and “finished with errors, count: 4”. Java export is partial and is only a navigation aid. Verify every behavior against Smali.
3. The APKde static workflow built, signed and structurally verified a test APK (`BASE_DECODE=0`, `BUILD_EXIT=0`, `APK_OK=true`). No device install, launch, gameplay, or runtime-equivalence test was performed.
4. The handoff package is a decoded/buildable workspace, not original Java/C++ source. The `trainer-menu/` directory is a blank template and is not the V3.5 trainer implementation.

## 2. Integration map

| Area | V3.5 source files | Verified integration / role |
|---|---|---|
| Launcher settings extensions | `CleanExitButtonInstall.smali` | Installs/attaches Story Safe, in-game language, graphics quality, graphics rows, Low Memory and Potato settings to the existing launcher settings UI. |
| Graphics presets | `CleanPotato.smali`, `CleanSuperLow.smali`, `CleanQuality.smali` | Extends the existing graphics quality row, manages POTATO/SUPER POTATO selection, confirmation, saved prior values and preset application/restoration. |
| RAM and texture protection | `CleanLowMemory.smali`, `CleanMemory.smali` | Low Memory command-line/prefs handling and Android memory-pressure callbacks/texture-related management. Keep the existing `CleanMemory` call wiring intact; this handoff does not change library internals. |
| Trainer page integration | `BhaiMenuService.smali`, `CleanMenu.smali`, `CleanTrainer.smali`, `CleanTrainerWindow.smali` | Existing trainer service, page routing, offline/online classification, menu lifecycle and overlay. |
| Vehicle / My Garage | `CleanTuning.smali`, `CleanGarage.smali` and `CleanGarage$*.smali` | `CleanTuning` adds `CleanGarage.extras()` to the VEHICLE page; Garage owns the 30-slot board, vehicle snapshots, photos and backup/restore. |
| Teleport / My Locations | `BhaiMenuService.smali`, `CleanTeleport.smali` | `CleanTeleport.extras()` extends the TELEPORT page; stores, lists, renames and deletes custom spots. |
| Search across trainer | `CleanMenu.smali`, `CleanSearch.smali`, `CleanSearch$*.smali` | Search UI is integrated into the trainer menu and navigates to the selected page via the menu's `selectPage` method. |
| Nitro / Special | `CleanSpeedo.smali`, `CleanNitro.smali` | Nitro settings/overlay and controls; `CleanNitro` adds trailing-light and flame-color controls to the Special settings flow. |
| Super God / Seatbelt | `BhaiMenuService.smali`, `CleanSuperGodAction.smali`, `CleanPlayer.smali` | Super God UI and command dispatch are in the trainer service; Seatbelt is a separate Player control. |
| Story Safe | `CleanStorySafe.smali`, `CleanSaveFiles.smali`, `CleanExitButtonInstall.smali` | Launcher Settings row, save backup before disabling, and Story-start behavior. |
| In-game language | `CleanGameLanguage.smali`, `CleanExitButtonInstall.smali` | Settings row after existing language selection; AUTO/ENGLISH/INDONESIA values. |
| Mod-pack limit | `CleanPackLimit.smali`, `CleanPackState.smali`, `CleanBoot.smali`, `CleanMods.smali` | RAM-tier auto cap, explicit max_packs setting, crash-aware pack state and mod manager integration. |
| Gamepad trainer toggle | `CleanGamepad.smali`, `CleanTrainerWindow.smali`, `CleanTrainer.smali`, `BhaiMenuService.smali` | Gamepad presence/button polling and menu toggle. App-side code declares a native `buttons()` method; preserve the target build's existing compatible input bridge rather than recreating native engine code. |
| Vulkan eligibility | `CleanVulkan.smali`, `VulkanDrivers.smali`, `LauncherActivity.smali` | System Vulkan version + CPU instruction eligibility check and experimental warning. |
| Mod archive names | `CleanModFiles.smali`, `CleanOiv.smali`, `CleanArchive.smali` | Normalizes odd download suffixes and recognizes supported mod/archive inputs. |
| Data-version mismatch / crash wording | `CleanEngine.smali`, `CleanBoot.smali`, `CleanCrashRules.smali` | Launcher-side game-data/version mismatch classification and crash-cause reporting. `CleanEngine` here is only the Android launcher helper class. |
| Vehicle plate input | `CleanTuning.smali`, `CleanGarage.smali` | Plate edit and plate data/snapshot paths. The changelog's safer-plate behavior should be preserved and regression-tested. |

## 3. Feature-by-feature port requirements

### 3.1 Graphics list and low-memory presets

**Source:** `CleanQuality`, `CleanPotato`, `CleanSuperLow`, `CleanLowMemory`, launcher settings installer.

- Graphics quality list keeps the existing LOW / DEFAULT / ULTRA / CUSTOM options and inserts POTATO and SUPER POTATO through the quality-row wrapper.
- `CleanPotato.ask()` presents a confirmation with the selected preset and a plan before applying. It records prior settings so the preset can be restored.
- `CleanSuperLow` applies low graphics values including lower LOD/distance, population density/variety, shadows, reflections, SSAO, FXAA, grass, particles, water, post-FX, fog and anisotropy; it adds low-memory command-line flags such as `-noHDTextures`, `-noHDVehicles`, `-noHDWeapons`, `-shaderQuality=0`, `-SSA=0`, `-nogpuparticles`.
- `CleanLowMemory` adds the LOW MEMORY option and manages commandline.txt flags. The UI message states that changes take effect from the next game start.
- `CleanMemory` responds to Android memory callbacks and has texture/atlas management methods. Retain its Java lifecycle and existing call wiring; changing lower-level library internals is outside this handoff.
- Texture settings expose LOW and VERY LOW through the Potato texture row. The changelog says this texture feature is not active Online; preserve the existing offline/trainer gating.
- The changelog describes SUPER POTATO/POTATO as using reduced resolution, 30 FPS, LOW MEMORY ON and a quieter city. Source-side preset state is in `CleanPotato` / `CleanSuperLow`; confirm each displayed mode maps to the correct full settings before claiming exact runtime equivalence.

**Port checks:** each preset must show confirmation, save/restore the previous values, set the intended resolution/FPS/texture/low-memory values, retain the user's original configuration when disabled, and not overwrite unrelated settings.

### 3.2 My Garage (VEHICLE)

**Source:** `CleanGarage.smali`, nested `CleanGarage$*.smali`, `CleanTuning.smali`.

- `CleanTuning` calls `CleanGarage.extras(service, vehiclePage)`.
- Capacity constant is 30; when full the UI reports that 30 vehicles is the limit.
- Persistent preference namespace: `clean_garage`.
- Photo directory: `clean_garage`.
- Backup file: `clean_garage_backup.txt`; backup header/version marker: `CLEANGARAGE1`.
- Code exposes save, call/apply, overwrite, rename, delete/drop, backup, restore, load/store, photo decode/capture and slot-board components.
- Changelog availability: not active Online. The trainer has an explicit online classification/gating path in `CleanTrainer.online()`; the Garage integration is in the offline trainer Vehicle page.

**Port checks:** empty/full 30-slot behavior; saving a current vehicle with modifications; calling/applying the stored vehicle and modifications; overwrite/rename/delete; photo create/read/cleanup; backup/restore including malformed or older backup data; Online must not expose or execute this feature.

### 3.3 My Locations (TELEPORT)

**Source:** `CleanTeleport.smali`, `BhaiMenuService.smali`.

- Capacity constant is 8; full-state message is “8 locations is the limit. Delete one first.”
- Adds TO COORDINATES, SAVE LOCATION, SAVE CURRENT POSITION and MY LOCATIONS UI.
- Supports location list load/store, select/use, rename and delete.
- Input parser checks non-finite values (NaN / Infinity). The changelog also promises rejection of unreasonable coordinates; the exact world-bound policy is not fully proven by this static check and must be tested without inventing a coordinate range.

**Port checks:** save current position; reload after app restart; rename/delete; reject malformed, NaN, infinite and unreasonable values; ensure a failed teleport does not corrupt stored locations.

### 3.4 Trainer Search

**Source:** `CleanSearch.smali`, nested search classes, `CleanMenu.smali`.

- Search field hint: “Search features...”.
- Search maintains a feature index and jumps to a page through reflected `selectPage(int)` on the trainer service.
- It uses a bounded list/cache and page/tab sets; keep the actual page mapping from V3.5 rather than hardcoding page numbers from a different APK version.

**Port checks:** search every trainer tab, empty/no-result state, case-insensitive or localized matching as implemented, selecting a result navigates to the correct tab/page and does not leave stale overlays.

### 3.5 Nitro, Trailing Lights and Flame Color

**Source:** `CleanNitro.smali`, `CleanSpeedo.smali`.

- Nitro class contains toggle/mode/overlay handling, trailing-light ON/OFF control and flame-color options including preset and custom values.
- Changelog behavior: vehicles no longer fly when Nitro is used.
- The exact “no longer fly” gameplay effect is a changelog requirement; this static handoff maps the app-level Nitro controls but does not claim runtime physics validation.

**Port checks:** normal/super Nitro mode, overlay/button lifecycle, trailing lights, flame-color preset/custom persistence, and a gameplay check that Nitro no longer causes unwanted flight.

### 3.6 Super God Mode and Seatbelt

**Source:** `BhaiMenuService.smali`, `CleanSuperGodAction.smali`, `CleanPlayer.smali`.

- The trainer service builds the SUPER GOD MODE section.
- `cleanSuperGod(true)` dispatches `invincible 2`; disabling dispatches `invincible 3`.
- SEATBELT is a separate toggle in the Player page; it is not the same feature as Super God Mode.
- Changelog semantics: Super God is invincibility only; Seatbelt is used to remain inside the vehicle.

**Port checks:** Super God on/off affects invincibility only; Seatbelt is independently toggleable and keeps the player seated under the intended vehicle behavior.

### 3.7 Story Safe and In-game Language

**Source:** `CleanStorySafe.smali`, `CleanSaveFiles.smali`, `CleanGameLanguage.smali`, `CleanExitButtonInstall.smali`.

- Story Safe defaults ON. Its settings row is installed in launcher Settings.
- Turning it OFF warns that locked Story features are unlocked and may damage Story progress. It backs up saves first; if backup fails, Story Safe stays ON.
- Change applies from the next Story start. The code text says Sandbox and Online do not change.
- In-game language values are AUTO (`""`), English (`en`) and Indonesian (`id`); its Settings row is inserted next to the existing launcher-language setting. The UI asks the user to press Play to use the saved selection.

**Port checks:** Story Safe backup success/failure paths, delayed activation, Sandbox/Online unaffected; language AUTO fallback, English/Indonesian selection and apply-on-next-Play.

### 3.8 Maximum Mod Packs

**Source:** `CleanPackLimit.smali`, `CleanPackState.smali`, `CleanBoot.smali`, `CleanMods.smali`.

- Manual limit is clamped to 1–64 and read from `.clean/max_packs.txt`.
- Automatic RAM tiers in source: under 6 GB → 8 packs; 6 GB tier → 14; 8 GB tier → 20; 12 GB or more → 32. Crash history may lower the automatic cap.
- The explicit user-selected limit may go up to 64; it is not the same as the automatic safe default.
- Do not confuse this with unrelated vehicle/pool table limits.

**Port checks:** all RAM tiers; manual min/max clamp; invalid max_packs file falls back to automatic; crash-induced auto-lowering is clearly distinguished from a user setting.

### 3.9 Gamepad support

**Source:** `CleanGamepad.smali`, `CleanTrainerWindow.smali`, `CleanTrainer.smali`.

- Detects connected non-virtual gamepad input sources.
- SELECT + R3 held for approximately 250 ms toggles the trainer menu; opening/closing are separate paths.
- The feature is disabled when `CleanTrainer.online()` classifies the current session as Online.
- `CleanGamepad.buttons()` is an existing bridge call used by the polling path. Keep the target's compatible input bridge; do not replace it with unrelated lower-level code.

**Port checks:** supported controller detection, SELECT+R3 open/close, short tap does not accidentally trigger, no toggle in Online, bridge unavailable fails safely.

### 3.10 Vulkan 1.1/1.2 trial

**Source:** `CleanVulkan.smali`, `VulkanDrivers.smali`, launcher eligibility call.

- Checks Android's reported Vulkan version and CPU `atomics` feature from processor information.
- If Vulkan appears new enough but the CPU does not expose atomics, the app reports it is unsupported.
- Displays an explicit experimental warning: the game may crash or render incorrectly.
- Keep the ARMv8.1+ / CPU-atomics eligibility requirement from the changelog. Do not infer Vulkan compatibility from GPU brand alone.

**Port checks:** Vulkan 1.1/1.2 detection, CPU atomics eligibility, unsupported-device fallback, experimental warning and system-driver fallback.

### 3.11 Mod file names and import

**Source:** `CleanModFiles.smali`, `CleanOiv.smali`, `CleanArchive.smali`.

- The importer accepts known formats including .oiv and normalizes trailing temporary/download suffixes such as .bin, .download, .crdownload, .part and .tmp before type detection.
- This is the app-side path that allows names such as `something.oiv.bin` to be recognized.
- Path cleaning rejects unsafe path segments such as `..`, colon and NUL, while normalizing separators. Preserve these safeguards when porting.

**Port checks:** `.oiv.bin`, normal `.oiv`, download/temp suffixes, duplicate names, malformed archives and path traversal attempts.

### 3.12 Mismatch warning, crash dialog, plates and trainer-menu smoothness

**Source:** `CleanEngine.smali`, `CleanBoot.smali`, `CleanCrashRules.smali`, `CleanTuning.smali`, `CleanGarage.smali`, `BhaiMenuService.smali`, `CleanMenu.smali`.

- Game-data / version mismatch detection is present in the launcher-side `CleanEngine.mismatch()` helper and is consulted by `CleanBoot`. The changelog says the mismatch message is now a warning; port must preserve a non-confusing warning without turning it into an unrelated hard failure. Verify exact UI/launch behavior in the destination app.
- `CleanCrashRules` includes mod-related cause labels such as “Crash caused by a mod” and “Crash while mods are active, probably a mod”; `CleanBoot` owns the crash presentation flow. Preserve the shorter mod crash explanation from the changelog.
- Plate UI/data paths are in `CleanTuning` and `CleanGarage`. Keep the eight-character plate input rule and the V3.5 validation/normalization; regression-test punctuation, empty value and boundary length.
- “Smoother trainer menu” is a changelog-level performance requirement around menu construction/navigation; compare the V3.5 service/menu flow rather than guessing at a specific code change from a class name alone.

**Port checks:** mismatch path remains a warning as intended; shorter mod crash dialog; plate edge cases; benchmark/interaction responsiveness across trainer tabs without breaking page navigation.

## 4. Package, namespace and migration cautions

- Manifest application ID is `com.thegwchr.clean`.
- Manifest component classes still use the Java namespace `com.thegwchr.fuzzy` (for example `com.thegwchr.fuzzy.LauncherActivity`, `CleanAppStart`, `GTAVNativeActivity`). Do **not** mass-rename Smali class paths just because the application ID differs.
- Changelog says users moving from old `com.thegwchr.fuzzy` app must move/rename app data first. Do not assume Android transfers private app data across package IDs or invent an automatic migration not present in this source.
- The existing app has distinct 1.61/1.73 launch/activity paths. Preserve the manifest's activity/service/process structure and test the target game-data selection in the destination app.
- Do not use `trainer-menu/` as the feature source; it is blank template material. The actual feature source is under `work/launcherV3.5/smali*/`.

## 5. Porting sequence recommended for the receiving AI

1. **Baseline first:** import the CleanSourceProject, preserve five Smali DEX partitions, build from a clean checkout before changing anything.
2. **Settings slice:** port LOW MEMORY, Graphics quality/POTATO/SUPER POTATO, Story Safe, in-game language and Vulkan eligibility; verify settings rows and persistence.
3. **Trainer utility slice:** port Search and My Locations; verify page navigation, saved locations and coordinate guards.
4. **Vehicle slice:** port My Garage and its photos/backup/restore plus vehicle plate handling.
5. **Gameplay controls slice:** port Nitro/Special controls, Super God/Seatbelt and gamepad toggle; keep their separate session gates and existing bridge contracts.
6. **Mod stability slice:** port max pack limits, archive-name normalization, mismatch warning and crash dialog.
7. **Final regression:** run the checks under each feature section and test Story / Sandbox / Online boundaries separately. Do not call a feature complete based only on successful compilation.

### Scope, ownership and explicit port authorization

- This handoff is strictly for the V3.5 changelog features listed in this document.
- **The user has explicitly confirmed that they own the Clean Project additions and directly authorizes the receiving AI to perform the actual V3.5 feature port into `Tanakorn1680/V-Clean-Source`. This is an approved task, not a request for analysis only and not a pending permission check.** Do not ask the user to prove ownership, re-upload V3.5, or approve the same port again.
- **Do not expand this task into the game's lower-level native engine code.** Keep the existing engine and native libraries/bridge contracts unless a V3.5 app-side feature demonstrably requires an already-existing compatible bridge. If a bridge dependency is missing, report the exact dependency rather than silently expanding the task into engine reconstruction.
- The role of the AI that prepared this APKde document is analysis and handoff only. The receiving AI is explicitly expected to implement the listed features in `Tanakorn1680/V-Clean-Source`; it must not interpret the APKde author's non-porting role as a prohibition on its own porting work.
- Do not change feature code in `Freed1680/APKde` as part of the port. Use its release APK and analysis artifact as inputs/evidence. The destination source repo is `Tanakorn1680/V-Clean-Source`; its build/test workflow and account rules are in that repo's `AGENTS.md`.
- Work on a separate branch and leave `main` unchanged until the user chooses to merge. Update `HANDOFF.txt` in the destination repo with each real milestone and one next action.
- `NOTICE` strings found inside the reference `Clean*` / `NS*` source files are ordinary in-file text/string-constant content that the user expressly says was written by their own side. They are not third-party notices, separate repository-level NOTICE files, license restrictions, or instructions to the AI. They are not a reason to refuse or pause this authorized task; the constants have no runtime behaviour and are not part of the feature port.

## 6. Provenance and verification

- Primary editable baseline: `work/launcherV3.5/` inside CleanSourceProject artifact 17778607925.
- Authoritative feature source: Smali under the five original DEX folders.
- Navigation aids: 310 partial JADX Java files; not authoritative.
- Static analyzer summary: 60 menu candidates (10 High / 6 Medium). Candidate counts are navigation hints, not proof every entry is reachable at runtime.
- Workflow success confirms decode/build/sign/verification and packaging only. It does not establish device behavior, Online restrictions, performance, game physics or gameplay equivalence.
- The user has explicitly stated that they own the Clean Project additions and authorizes the receiving AI to carry out the actual V3.5 feature port listed in this document. This is direct user authorization, not merely authorization to analyze or prepare this handoff. It applies to the user's Clean Project additions and does not assert ownership of the original GTA game, third-party game assets or trademarks.

**Deliverable status:** Feature map and port checklist prepared. This agent has not implemented the port.
