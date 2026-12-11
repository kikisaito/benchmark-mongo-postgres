#!/usr/bin/env bash
# Uso: tools/capture.sh <id> "<titulo>" <comando...>
# Ejecuta el comando, guarda el log y una captura PNG en evidencias/.
set -o pipefail
ID="$1"; TITLE="$2"; shift 2
DIR="$(cd "$(dirname "$0")/.." && pwd)/evidencias"
LOG="$DIR/$ID.log"
{ echo "\$ $*"; bash -c "$*" 2>&1; } | tee "$LOG"
node "$(dirname "$0")/render_capture.js" "$TITLE" "$LOG" "$DIR/$ID.png" >/dev/null 2>&1 || echo "(captura no generada)"
