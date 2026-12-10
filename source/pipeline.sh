#!/bin/sh
# usage: pipeline.sh <input.ttf> <workdir> <output.ttf> [additions.json regular|bold]
set -e
SRC=$(cd "$(dirname "$0")" && pwd)
IN=$(realpath "$1"); OUT=$(realpath -m "$3")
[ -n "$4" ] && SPEC=$(realpath "$4")
mkdir -p "$2"; cd "$2"
export ADDITIONS="$SPEC"
python3 "$SRC/decomp.py" "$IN" > decomp.txt
python3 "$SRC/gen.py" "$IN"
python3 "$SRC/genpos.py" "$IN"
cat gsub.fea gpos.fea > features.fea
python3 "$SRC/build.py" "$IN" "$OUT" features.fea gsub_meta.json $SPEC
if [ -n "$4" ]; then
  python3 "$SRC/additions.py" "$OUT" "$OUT" "$SPEC" "${5:-regular}"
fi
