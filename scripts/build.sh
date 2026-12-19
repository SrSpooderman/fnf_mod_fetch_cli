#!/usr/bin/env bash
# Build dist/fnf-mod-fetch.pyz (needs python3 >= 3.10) and dist/fnf-mod-fetch
# (standalone binary). Dependency versions come from uv.lock.
set -euo pipefail
cd "$(dirname "$0")/.."
rm -rf dist build
mkdir -p dist

uv export --frozen --no-dev --no-emit-project --no-hashes -o build-requirements.txt >/dev/null
trap 'rm -f build-requirements.txt' EXIT

# Zipapp: pure-Python dependencies plus the package, run by the system python3.
uv run --frozen --group build shiv \
    --python "/usr/bin/env python3" \
    --console-script fnf-mod-fetch \
    --compressed --reproducible \
    -o dist/fnf-mod-fetch.pyz \
    -r build-requirements.txt .

if [[ "${SKIP_BINARY:-0}" != "1" ]]; then
    uv run --frozen --group build pyinstaller \
        --onefile --name fnf-mod-fetch --clean --noconfirm \
        --distpath dist --workpath build/pyinstaller --specpath build \
        --collect-data textual --collect-data fnf_mod_fetch \
        --collect-submodules textual.widgets \
        scripts/entry.py
fi

(cd dist && sha256sum fnf-mod-fetch* > SHA256SUMS)
ls -lh dist
