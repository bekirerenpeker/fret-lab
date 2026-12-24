#!/usr/bin/env bash
# Starts FretLab (Linux, untested):  bash commands/linux/run.sh
cd "$(dirname "$0")/../../src" || exit 1
if [ ! -x ../.venv/bin/python ]; then
    echo "FretLab isn't set up yet: run bash commands/linux/setup.sh first."
    exit 1
fi
exec ../.venv/bin/python -m gui.main "$@"
