#!/usr/bin/env bash
# 本地一键质检，与 .github/workflows/ci.yml 的门禁保持一致。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REQ="$(mktemp)"
trap 'rm -f "$REQ"' EXIT

cd "$ROOT/product/server"
uv sync --dev --frozen
uv run ruff check boxgrid tests
uv run mypy boxgrid || echo "warning: mypy 未通过（工作区规范允许软失败）" >&2
uvx bandit -c pyproject.toml -r boxgrid -q || true

uv export --frozen --no-emit-project --format requirements-txt --no-hashes > "$REQ"
uvx pip-audit@2.10.1 --disable-pip --no-deps -r "$REQ" --progress-spinner off

uv run pytest --cov --cov-report=term-missing
uv run coverage report

cd "$ROOT"
# 质检统一走公共演示种子，避免本机私有 seed.local.js 影响语法检查与测试
SEED_PUBLIC_ONLY=1 sh scripts/sync-shared.sh
find product/web assets test mp -name '*.js' -not -path '*/node_modules/*' -print0 \
  | xargs -0 -n1 node --check
node --test product/web/test/*.test.js
node test/engine.test.js
node mp/test/store.test.js
