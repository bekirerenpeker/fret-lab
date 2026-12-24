#!/usr/bin/env bash
# Updates yt-dlp (YouTube downloads): run it when downloading from YouTube stops working.
cd "$(dirname "$0")/../.." || exit 1
if [ ! -x .venv/bin/python ]; then
    echo "FretLab isn't set up yet: run bash commands/linux/setup.sh first."
    exit 1
fi
.venv/bin/python -m pip install --upgrade yt-dlp && echo "Updated."
