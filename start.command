#!/bin/bash
# Double-click on a Mac, or run ./start.command. The first run installs what it needs into this folder only.
cd "$(dirname "$0")" || exit 1
PY=.venv-weil/bin/python
if ! "$PY" -c "import weil_ai, langchain, google.adk" 2>/dev/null; then
  for c in python3.13 python3.12 python3.11 python3; do
    if command -v "$c" >/dev/null && "$c" -c 'import sys; sys.exit(not (3, 11) <= sys.version_info[:2] <= (3, 13))' 2>/dev/null; then FOUND=$c; break; fi
  done
  if [ -z "$FOUND" ]; then
    # The SDK cannot be installed on Python 3.14 or later, so fetch a private 3.13. Nothing outside this folder changes.
    echo "No Python 3.11 to 3.13 found. Downloading a private copy of 3.13 into this folder."
    export UV_PYTHON_INSTALL_DIR="$PWD/.tools/pythons" UV_CACHE_DIR="$PWD/.tools/cache"
    python3 -m venv --clear .tools && .tools/bin/python -m pip install -q --disable-pip-version-check uv \
      && .tools/bin/uv python install -q --no-bin 3.13 && FOUND=$(.tools/bin/uv python find --managed-python 3.13)
    [ -n "$FOUND" ] || { echo "That failed. Install Python 3.13 from python.org and start again."; exit 1; }
  fi
  echo "First run: installing with $FOUND. This takes a minute or two."
  "$FOUND" -m venv --clear .venv-weil && "$PY" -m pip install -q --disable-pip-version-check -r requirements.txt || { echo "Installation failed. The reason is above."; exit 1; }
fi
exec "$PY" run.py "$@"
