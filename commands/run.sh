#!/usr/bin/env bash
# Starts FretLab:  bash commands/run.sh  (Linux; also Git Bash on Windows; works from anywhere)
# Runs the app with the project's virtual environment, from src/ (as `python -m gui.main` there).
# Untested on Linux: the app is developed on Windows.
set -e
root="$(cd "$(dirname "$0")/.." && pwd)"
python="$root/.venv/bin/python"
[ -x "$python" ] || python="$root/.venv/Scripts/python.exe"  # a Windows venv (Git Bash)
if [ ! -x "$python" ]; then
    echo "No virtual environment at .venv" >&2
    exit 1
fi
cd "$root/src"
exec "$python" -m gui.main "$@"
