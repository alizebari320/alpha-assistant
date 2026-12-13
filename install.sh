#!/usr/bin/env bash
set -eu
cd "$(dirname "$(realpath "$0")")"
data="${XDG_DATA_HOME:-$HOME/.local/share}/alpha-assistant"
config="${XDG_CONFIG_HOME:-$HOME/.config}/alpha-assistant"
export PATH="$PATH:$HOME/.local/bin:$HOME/.opencode/bin"
for bin in pw-record pw-play opencode uv gsettings node npm curl; do
    if ! command -v "$bin" >/dev/null; then
        echo "Missing $bin. See README.md for installation instructions." >&2
        exit 1
    fi
done
/usr/bin/python3 - <<'PY'
import gi
gi.require_version('Gdk','3.0')
gi.require_version('Gtk','3.0')
gi.require_version('WebKit2','4.1')
from gi.repository import Gtk, WebKit2
if not Gtk.init_check()[0]:
    raise SystemExit('Run the installer inside your GNOME desktop session.')
PY
umask 077
mkdir -p "$data" "$config"
npm ci --ignore-scripts --no-audit --no-fund
if [[ ! -x "$data/venv/bin/python" ]]; then
    uv venv --python 3.12 "$data/venv"
fi
uv pip install --python "$data/venv/bin/python" -r requirements.txt
"$data/venv/bin/python" speech.py --prepare
if [[ -n "${1:-}" ]]; then
    /usr/bin/python3 - "$config/opencode.json" "$1" <<'PY'
import json, sys
from pathlib import Path
path = Path(sys.argv[1])
if path.exists():
    raise SystemExit(f'Model settings already exist. Edit {path} to change models, or run the installer without arguments.')
path.write_text(json.dumps({'$schema': 'https://opencode.ai/config.json', 'model': sys.argv[2]}, indent=2) + '\n')
PY
fi
/usr/bin/python3 shortcuts.py
echo 'Ready. Press Alt+A to start or Alt+Shift+Space for chat. Click the A7 logo for settings.'
echo 'Run ./install-voices.sh for additional English and Arabic voices, or ./install-languages.sh for Kurdish.'
