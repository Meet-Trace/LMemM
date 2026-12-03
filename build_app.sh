#!/usr/bin/env bash
# Build Trace.app into dist/. Alias mode: the app runs this repo's code and keeps data/ here,
# so `git pull` updates it. Usage: ./build_app.sh [--standalone]
set -eu
cd "$(dirname "$0")"
if [ -x .venv/bin/python ]; then PY=.venv/bin/python; else PY=python3; fi
"$PY" -m pip install -q py2app
if [ "${1:-}" = "--standalone" ]; then
  PYTHONPATH=src "$PY" -c 'import dictation; assert dictation.ensure_listener(), "Build the voice helper before packaging"'
fi
rm -rf build dist
if [ "${1:-}" = "--standalone" ]; then
  "$PY" setup.py py2app
else
  "$PY" setup.py py2app -A
fi
bash scripts/sign_app.sh dist/Trace.app
if [ "${1:-}" = "--standalone" ]; then
  test -f dist/Trace.app/Contents/Resources/standalone.json
  dist/Trace.app/Contents/MacOS/Trace --trace-worker diagnostics
fi
echo "built dist/Trace.app — distribution needs Developer ID and notarization"
