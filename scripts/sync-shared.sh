#!/bin/sh
# 把 web 版与小程序版共用的纯逻辑文件同步过去。
# engine.js / seed.js 都是 UMD，两端通用；只有一份源文件在 assets/。
set -e

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$ROOT/assets"
DST="$ROOT/mp/miniprogram/utils"

mkdir -p "$DST"

for f in engine.js seed.js; do
  cp "$SRC/$f" "$DST/$f"
  printf '// 由 scripts/sync-shared.sh 从 assets/%s 复制，不要手改这个文件\n' "$f" > "$DST/$f.tmp"
  cat "$DST/$f" >> "$DST/$f.tmp"
  mv "$DST/$f.tmp" "$DST/$f"
  echo "synced: $f"
done

echo "done. 源文件 hash:"
shasum -a 256 "$SRC/engine.js" "$SRC/seed.js" | awk '{print "  " substr($1,1,12) "  " $2}'
