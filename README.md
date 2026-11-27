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
3. Download `app.work.zip`, unzip, edit, zip it again (the folder `app/` must be at the top
   level of the zip, same name as before), then re-upload it to the release
   (delete the old asset or upload with the same name).
4. Actions > **Build** > Run workflow > enter the tag.
5. The signed APK appears in the artifact `signed-apk` and is attached to the release.

Artifact `decompiled` always holds `java/` too (readable Java, read-only, cannot be rebuilt).

## Notes
- Signed with a debug key: different signature from the original. Uninstall the original first;
  apps that check signatures / Play Integrity may refuse to run.
- Heavily obfuscated or tamper-protected apps may fail to rebuild.
- Use only on your own apps or with permission.
