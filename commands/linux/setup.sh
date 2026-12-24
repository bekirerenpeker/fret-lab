#!/usr/bin/env bash
# FretLab setup (Linux, untested):  bash commands/linux/setup.sh
# Makes the virtual environment (.venv) and installs everything in requirements.txt. Run it again to repair.
set -e
cd "$(dirname "$0")/../.."
echo "FretLab setup"

missing() { echo "$1"; exit 1; }
command -v python3.12 >/dev/null || missing "Python 3.12 is not installed (e.g. sudo apt install python3.12 python3.12-venv)."
command -v git >/dev/null || missing "Git is not installed (e.g. sudo apt install git): needed to download madmom."
command -v cc >/dev/null || missing "No C compiler (e.g. sudo apt install build-essential python3.12-dev): needed to build madmom."

if [ ! -x .venv/bin/python ]; then
    echo "Making the virtual environment (.venv)..."
    python3.12 -m venv .venv || missing "Couldn't make the virtual environment (e.g. sudo apt install python3.12-venv)."
fi
.venv/bin/python -m pip install --upgrade pip

requirements=requirements.txt
if command -v nvidia-smi >/dev/null; then
    echo "NVIDIA GPU found: installing PyTorch with CUDA."
else
    echo "No NVIDIA GPU found: installing the CPU version of PyTorch (the models will be slow)."
    requirements="$(mktemp)"
    grep -v '^--extra-index-url' requirements.txt | sed 's/+cu128//' > "$requirements"
fi
echo "Installing the packages: this downloads a few GB and can take a while..."
.venv/bin/python -m pip install -r "$requirements"
echo
echo "Setup finished. Start FretLab with: bash commands/linux/run.sh"
