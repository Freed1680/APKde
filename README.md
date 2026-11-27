# apk-actions

Decompile / rebuild APKs with GitHub Actions. Nothing to install locally.
**Use a PRIVATE repo** (your APKs would otherwise be public).

## A) Small APK (under ~50 MB): use input/
1. Put `app.apk` in `input/`, push -> **Decompile** runs, commits the full `work/app/`.
2. Edit `work/app/`, push -> **Build** runs.
3. Download artifact `signed-apk` from the run page.

## B) Large APK: use a Release (slim, source-like project)
1. Releases > Draft a new release > new tag (e.g. `v1`) > attach `app.apk` > **Publish**.
   Keep `app.apk` on the release: Build needs it.
2. **Decompile** runs automatically and attaches two SMALL files to the release:
   - `app.work.zip`  the editable project (what you rebuild from):
     `AndroidManifest.xml`, `apktool.yml`, `res/**/*.xml`, and `smali*/` of YOUR packages only
   - `app.src.zip`   readable Java (jadx Gradle project) of your packages, for reading only
   Not included: assets, native libs, images, third-party library code.
3. Edit files in `app.work.zip` (only what you need; or put just the changed files, same paths,
   into a `fix.patch.zip`).
4. Re-upload `app.work.zip` (or `fix.patch.zip`) to the release.
5. Actions > **Build** > Run workflow > enter the tag. Build decodes the original `app.apk` in
   full, lays your edited files on top, rebuilds and signs it. Result: artifact `signed-apk`,
   also attached to the release.

By default "your packages" = the `package` in the manifest (e.g. `com.example.myapp`).
If the app code lives elsewhere, run Decompile manually (Actions > Decompile > Run workflow) and
fill `keep`, e.g. `com.example.myapp,com.example.core`.

## Limits (be aware)
- The original source code cannot be recovered from an APK. `app.src.zip` is jadx's best guess:
  often has errors and is NOT meant to be compiled back. Rebuilding works through smali.
- Edits cannot delete files (they are laid on top of the original). Changing images/assets:
  put the new file in a patch zip with the same path as in the original decode.
- Signed with a debug key: different signature from the original. Uninstall the original first;
  apps that check signatures / Play Integrity may refuse to run.
- Heavily obfuscated or tamper-protected apps may fail to rebuild.
- Use only on your own apps or with permission.
