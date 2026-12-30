#!/bin/sh
# 把 web 版与小程序版共用的纯逻辑文件同步过去。
# engine.js / seed.js 都是 UMD，两端通用；只有一份源文件在 assets/。
#
# seed.js 的源文件选择：
#   - 设 SEED_PUBLIC_ONLY=1，或本机没有 assets/seed.local.js 时：用公共演示种子 assets/seed.js
#   - 本机存在被 git 忽略的 assets/seed.local.js（个人种子覆盖文件）时：优先用它
set -e

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$ROOT/assets"
DST="$ROOT/mp/miniprogram/utils"

mkdir -p "$DST"

sync_one() {
  src="$1"; dst="$2"
  printf '// 由 scripts/sync-shared.sh 生成，不要手改这个文件\n' > "$DST/$dst.tmp"
  cat "$src" >> "$DST/$dst.tmp"
  mv "$DST/$dst.tmp" "$DST/$dst"
  echo "synced: $dst  <-  $src"
}

sync_one "$SRC/engine.js" engine.js

SEED_SRC="$SRC/seed.js"
if [ "${SEED_PUBLIC_ONLY:-0}" != "1" ] && [ -f "$SRC/seed.local.js" ]; then
  SEED_SRC="$SRC/seed.local.js"
fi
sync_one "$SEED_SRC" seed.js

hash_one() {
  if command -v shasum >/dev/null 2>&1; then shasum -a 256 "$1"; else sha256sum "$1"; fi
}

echo "done. 源文件 hash:"
hash_one "$SRC/engine.js" | awk '{print "  " substr($1,1,12) "  " $2}'
hash_one "$SEED_SRC" | awk '{print "  " substr($1,1,12) "  " $2}'
