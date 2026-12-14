#!/usr/bin/env bash
set -euo pipefail
: "${APKTOOL_JAR:?APKTOOL_JAR must point to the pinned Apktool JAR}"
exec java -jar "$APKTOOL_JAR" "$@"
