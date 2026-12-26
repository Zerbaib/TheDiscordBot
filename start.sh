#!/usr/bin/env bash
# Start the bot on Linux, macOS or Git Bash on Windows:
#   1. create / activate the virtual environment (.venv)
#   2. install or update the requirements
#   3. check the code with ruff and pyright (same checks as the editor)
#   4. start the database (set it up on first launch) then the bot
# Usage: ./start.sh [--no-check]   (--no-check skips step 3)
set -euo pipefail
cd "$(dirname "$0")"

fail() {
    echo
    echo "Start aborted: $1 (or use --no-check to skip the checks)." >&2
    exit 1
}

case "$(uname -s)" in
    MINGW* | MSYS* | CYGWIN*) windows=1 venv_bin=.venv/Scripts ;;
    *) windows=0 venv_bin=.venv/bin ;;
esac

if [ ! -x "$venv_bin/python" ] && [ ! -x "$venv_bin/python.exe" ]; then
    echo "[1/4] Creating the virtual environment..."
    if [ "$windows" = 1 ]; then
        py -3.13 -m venv .venv 2>/dev/null || python -m venv .venv
    else
        python3 -m venv .venv
    fi
fi
echo "[1/4] Activating the virtual environment"
# shellcheck disable=SC1091
source "$venv_bin/activate"

echo "[2/4] Installing / updating the requirements"
python -m pip install --quiet --upgrade pip
python -m pip install --quiet --upgrade \
    -r requirements.txt -r requirements-dev.txt

if [ "${1:-}" = "--no-check" ]; then
    echo "[3/4] Checks skipped"
else
    echo "[3/4] Checking the code: ruff"
    ruff check . || fail "ruff found errors"
    ruff format --check . || fail "some files are not formatted"
    # pyright runs on Node.js, whose default memory limit is a quarter of
    # the RAM: too low on a small server (out of memory). Raise it, and skip
    # pyright when there is really not enough free RAM (ruff still ran)
    free_mb=$(awk '/^MemAvailable:/ {print int($2 / 1024)}' /proc/meminfo \
        2>/dev/null || true)
    if [ -n "$free_mb" ] && [ "$free_mb" -lt 700 ]; then
        echo "[3/4] pyright skipped: only ${free_mb} MB of free RAM (700 needed)"
    else
        echo "[3/4] Checking the code: pyright strict"
        NODE_OPTIONS="${NODE_OPTIONS:---max-old-space-size=1024}" pyright \
            || fail "pyright found errors"
    fi
fi

echo "[4/4] Starting the database and the bot (Ctrl+C to stop)"
if [ "$windows" = 1 ]; then
    # Portable MariaDB in .mariadb/, stopped together with the bot
    exec python db_server.py --bot
fi
# Linux: start the system MariaDB. On first launch, db_setup.py installs it
# if needed, creates the database and its user and fills config.json
python db_setup.py || exit 1
exec python main.py
