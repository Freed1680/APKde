# apk-actions

Decompile / rebuild APKs with GitHub Actions. Nothing to install locally.
**Use a PRIVATE repo** (your APKs would otherwise be public).

## A) Small APK (under ~50 MB): use input/
1. Put `app.apk` in `input/`, push -> **Decompile** runs, commits `work/app/`.
2. Edit `work/app/`, push -> **Build** runs.
3. Download artifact `signed-apk` from the run page.

## B) Large APK (git blocks files over 100 MB): use a Release
Release files can be up to 2 GiB each.
1. Releases > Draft a new release > new tag (e.g. `v1`) > attach `app.apk` > **Publish**.
2. **Decompile** runs automatically and attaches `app.work.zip` to that release.
   (Or run it manually: Actions > Decompile > Run workflow > enter the tag.)
3. Edit WITHOUT unzipping everything: pull out only the files you change
   (e.g. `unzip app.work.zip "app/AndroidManifest.xml" "app/smali/com/foo/Bar.smali"`,
   or open the zip in 7-Zip and extract just those files), edit them, then pack only the
   changed files, keeping their paths, into a small patch zip:
   `zip fix.patch.zip app/smali/com/foo/Bar.smali`
   (the name must end with `.patch.zip`). Attach it to the same release.
4. Actions > **Build** > Run workflow > enter the tag. `*.patch.zip` files are laid on top of
   `*.work.zip`, so you never re-upload the huge zip. (A patch can add/replace files, not delete.)
5. The signed APK appears in the artifact `signed-apk` and is attached to the release.

Tip: to find which file to edit, read `java/` (artifact `decompiled`). `com/foo/Bar.java`
corresponds to `app/smali/com/foo/Bar.smali` (or `smali_classes2/`, `smali_classes3/`, ...).

Artifact `decompiled` always holds `java/` too (readable Java, read-only, cannot be rebuilt).

## Notes
- Signed with a debug key: different signature from the original. Uninstall the original first;
  apps that check signatures / Play Integrity may refuse to run.
- Heavily obfuscated or tamper-protected apps may fail to rebuild.
- Use only on your own apps or with permission.
