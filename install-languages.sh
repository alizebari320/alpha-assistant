#!/usr/bin/env bash
set -eu
cd "$(dirname "$(realpath "$0")")"
data="${XDG_DATA_HOME:-$HOME/.local/share}/alpha-assistant"
venv="$data/kurdish-venv"
export PATH="$PATH:$HOME/.local/bin"
umask 077
if [[ $# -eq 0 ]]; then
    set -- kmr ckb
fi
for code in "$@"; do
    case "$code" in
        kmr|ckb) ;;
        *) echo 'Choose kmr (Badini) or ckb (Sorani).' >&2; exit 1 ;;
    esac
done
if [[ ! -x "$venv/bin/python" ]]; then
    uv venv --python 3.12 "$venv"
fi
if ! "$venv/bin/python" -c 'import torch; from transformers import Wav2Vec2BertForCTC, WhisperForConditionalGeneration, Wav2Vec2BertProcessor, WhisperProcessor' 2>/dev/null; then
    uv pip install --python "$venv/bin/python" torch==2.8.0 --index-url https://download.pytorch.org/whl/cpu
    uv pip install --python "$venv/bin/python" transformers==5.27.0
fi
"$data/venv/bin/python" language_packs.py "$@"
echo 'Local Kurdish packs installed. Select your language in Voice.'
