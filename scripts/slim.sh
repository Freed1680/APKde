#!/usr/bin/env bash
# usage: scripts/slim.sh <n> [com.pkg1,com.pkg2]
# Shrinks work/<n> (apktool) and java/<n> (jadx) to "source-like" text files:
# your app's packages + manifest + res xml. Binaries and libraries are dropped;
# the Build workflow regenerates them from the original APK.
#
# NOTE: slim output is for READING / SEARCHING classes only. It is NOT a buildable project:
# anything outside the kept packages/classes is gone. Use a full decode (apktool d) to get a project you can build.
#
# Optional environment (all backward compatible; with none of them set the script behaves exactly as before):
#   SLIM_WORK_DIR=work           directory that holds the apktool trees   (default: work)
#   SLIM_JAVA_DIR=java           directory that holds the jadx trees      (default: java)
#   KEEP_PACKAGES_FILE=file      one package per line (keep-packages.txt from the analyzer); '#' comments allowed
#   KEEP_CLASSES_FILE=file       one class per line, dotted, nested as Outer$Inner (keep-classes.txt); '#' comments allowed
#   For a class, smali keeps Class.smali and Class$*.smali; jadx keeps the outer Class.java (nested classes live inside it).
set -e
shopt -s nullglob
n="$1"; keep="$2"
WORK_ROOT="${SLIM_WORK_DIR:-work}"; JAVA_ROOT="${SLIM_JAVA_DIR:-java}"
W="$WORK_ROOT/$n"; J="$JAVA_ROOT/$n"

read_list() {   # print the entries of a keep file: comments, blanks and CRs removed
  [ -n "$1" ] && [ -f "$1" ] || return 0
  sed -e 's/#.*//' -e 's/\r//' -e 's/[[:space:]]//g' "$1" | grep -v '^$' || true
}

KS=(); CS=()
if [ -n "$keep" ]; then IFS=',' read -ra KS <<< "$keep"; fi
while IFS= read -r line; do if [ -n "$line" ]; then KS+=("$line"); fi; done < <(read_list "$KEEP_PACKAGES_FILE")
while IFS= read -r line; do if [ -n "$line" ]; then CS+=("$line"); fi; done < <(read_list "$KEEP_CLASSES_FILE")

if [ ${#KS[@]} -eq 0 ] && [ ${#CS[@]} -eq 0 ]; then
  keep=$(grep -o 'package="[^"]*"' "$W/AndroidManifest.xml" | head -1 | cut -d'"' -f2)
  [ -n "$keep" ] || { echo "Cannot detect the app package; pass it via the 'keep' input"; exit 1; }
  IFS=',' read -ra KS <<< "$keep"
fi
echo "[$n] keeping ${#KS[@]} package(s) and ${#CS[@]} class(es)"
if [ ${#KS[@]} -gt 0 ]; then echo "[$n] packages: ${KS[*]}"; fi

keep_only() {   # keep only the wanted packages and classes inside directory $1 ($2 = smali | java)
  local dir="$1" ext="$2" tmp k c p d base f
  tmp=$(mktemp -d)
  for k in "${KS[@]}"; do
    k="${k// /}"; k="${k%.\*}"; p="${k//./\/}"
    if [ -d "$dir/$p" ]; then mkdir -p "$tmp/$p"; cp -a "$dir/$p/." "$tmp/$p/"; fi
  done
  for c in "${CS[@]}"; do
    c="${c// /}"; p="${c//./\/}"
    if [ "$ext" = java ]; then
      p="${p%%\$*}"                                   # nested classes are inside the outer .java file
      if [ -f "$dir/$p.java" ]; then mkdir -p "$tmp/$(dirname "$p")"; cp -a "$dir/$p.java" "$tmp/$p.java"; fi
    else
      d=$(dirname "$p"); base=$(basename "$p")
      if [ -d "$dir/$d" ]; then
        while IFS= read -r -d '' f; do
          mkdir -p "$tmp/$d"; cp -a "$f" "$tmp/$d/"
        done < <(find "$dir/$d" -maxdepth 1 -type f \( -name "$base.smali" -o -name "$base"'$*.smali' \) -print0)
      fi
    fi
  done
  rm -rf "$dir"; mkdir -p "$dir"; cp -a "$tmp/." "$dir/"; rm -rf "$tmp"
}

# --- apktool project: smali of your packages/classes + manifest + res xml
for d in "$W"/smali*; do keep_only "$d" smali; done
if [ -d "$W/res" ]; then
  find "$W/res" -type f ! -name '*.xml' -delete
  find "$W/res" -type f -name 'public.xml' -delete
fi
rm -rf "$W/assets" "$W/lib" "$W/unknown" "$W/original" "$W/kotlin"
find "$W" -type d -empty -delete

# --- jadx project: readable Java of your packages/classes + res xml
if [ -d "$J" ]; then
  src=$(find "$J" -type d \( -path '*/src/main/java' -o -name sources \) | head -1)
  if [ -n "$src" ]; then keep_only "$src" java; fi
  find "$J" -type d \( -name assets -o -name jniLibs -o -name lib \) -prune -exec rm -rf {} +
  find "$J" -type f -path '*res/*' ! -name '*.xml' -delete
  find "$J" -type f -size +2M -delete
  find "$J" -type d -empty -delete
fi
du -sh "$W" "$J" 2>/dev/null || true
