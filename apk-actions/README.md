# apk-actions

Decompile / rebuild APKs with GitHub Actions. Nothing to install locally.

**Use a PRIVATE repo** (your APKs would otherwise be public).

## Decompile
1. Put `app.apk` in `input/` and push.
2. Actions > **Decompile** runs automatically.
3. Result:
   - `work/app/`  committed to the repo (smali, res, manifest) - this is what you edit
   - Artifact `decompiled`: `work/` + `java/` (readable Java, read-only, cannot be rebuilt)

## Rebuild
1. Edit files in `work/app/` and push.
2. Actions > **Build** runs automatically.
3. Download artifact `signed-apk` from the run page.

Both workflows can also be started manually (Actions > pick one > Run workflow).

## Notes
- Signed with a debug key: different signature from the original. Uninstall the original first;
  apps that check signatures / Play Integrity may refuse to run.
- Heavily obfuscated or tamper-protected apps may fail to rebuild.
- Use only on your own apps or with permission.
