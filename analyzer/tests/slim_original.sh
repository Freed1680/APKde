#!/usr/bin/env bash
# usage: scripts/slim.sh <name> [com.pkg1,com.pkg2]
# Shrinks work/<name> (apktool) and java/<name> (jadx) to "source-like" text files:
# your app's packages + manifest + res xml. Binaries and libraries are dropped;
# the Build workflow regenerates them from the original APK.
set -e
shopt -s nullglob
n="$1"; keep="$2"
W="work/$n"; J="java/$n"

if [ -z "$keep" ]; then
  keep=$(grep -o 'package="[^"]*"' "$W/AndroidManifest.xml" | head -1 | cut -d'"' -f2)
fi
[ -n "$keep" ] || { echo "Cannot detect the app package; pass it via the 'keep' input"; exit 1; }
echo "[$n] keeping packages: $keep"
IFS=',' read -ra KS <<< "$keep"

keep_only() {   # keep only the wanted package paths inside directory $1
  local dir="$1" tmp k p
  tmp=$(mktemp -d)
  for k in "${KS[@]}"; do
    k="${k// /}"; p="${k//./\/}"
    if [ -d "$dir/$p" ]; then mkdir -p "$tmp/$p"; cp -a "$dir/$p/." "$tmp/$p/"; fi
  done
  rm -rf "$dir"; mkdir -p "$dir"; cp -a "$tmp/." "$dir/"; rm -rf "$tmp"
}

# --- apktool project: smali of your packages + manifest + res xml
for d in "$W"/smali*; do keep_only "$d"; done
if [ -d "$W/res" ]; then
  find "$W/res" -type f ! -name '*.xml' -delete
  find "$W/res" -type f -name 'public.xml' -delete
fi
rm -rf "$W/assets" "$W/lib" "$W/unknown" "$W/original" "$W/kotlin"
find "$W" -type d -empty -delete

# --- jadx project: readable Java of your packages + res xml
if [ -d "$J" ]; then
  src=$(find "$J" -type d \( -path '*/src/main/java' -o -name sources \) | head -1)
  if [ -n "$src" ]; then keep_only "$src"; fi
  find "$J" -type d \( -name assets -o -name jniLibs -o -name lib \) -prune -exec rm -rf {} +
  find "$J" -type f -path '*res/*' ! -name '*.xml' -delete
  find "$J" -type f -size +2M -delete
  find "$J" -type d -empty -delete
fi
du -sh "$W" "$J" 2>/dev/null || true
