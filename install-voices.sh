#!/usr/bin/env bash
set -eu
cd "$(dirname "$(realpath "$0")")"
data="${XDG_DATA_HOME:-$HOME/.local/share}/alpha-assistant"
umask 077
if [[ $# -eq 0 ]]; then
    set -- Amy Ryan Alan Kareem
fi
"$data/venv/bin/python" speech.py --voices "$@"
