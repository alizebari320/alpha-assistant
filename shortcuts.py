"""Install or remove ALPHA's GNOME custom shortcuts."""

import os
import shlex
import sys
from pathlib import Path

from gi.repository import Gio

BASE = 'org.gnome.settings-daemon.plugins.media-keys'
KEY = 'custom-keybindings'
PREFIX = '/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/alpha-assistant-'
COMMANDS = {'toggle': ('ALPHA ASSISTANT · On / off', '<Alt>a'),
            'mute': ('ALPHA ASSISTANT · Mute / unmute microphone', '<Alt>z'),
            'mute-voice': ('ALPHA ASSISTANT · Mute / unmute voice', '<Alt>x'),
            'screen': ('ALPHA · Analyze screen', '<Alt>s'),
            'dictate': ('ALPHA · Dictate', '<Alt>d'),
            'history': ('ALPHA · History', '<Alt>h'),
            'cancel': ('ALPHA · Cancel', '<Alt>q'),
            'chat': ('ALPHA · Text input', '<Alt><Shift>space'),
            'memory': ('ALPHA · Memory', '<Alt>m'),
            'tasks': ('ALPHA · Tasks', '<Alt>t')}


def shortcut(path):
    return Gio.Settings.new_with_path(BASE + '.custom-keybinding', path)


def launcher(script, remove):
    applications = Path(os.getenv('XDG_DATA_HOME', Path.home()/'.local/share')) / 'applications'
    path = applications / 'alpha-assistant.desktop'
    if path.exists() and 'X-Alpha-Launcher=true' not in path.read_text():
        print(f'Existing launcher kept at {path}')
        return
    if remove:
        path.unlink(missing_ok=True)
        return
    applications.mkdir(parents=True, exist_ok=True)
    path.write_text(f'''[Desktop Entry]
Type=Application
Name=ALPHA Assistant
Comment=Chat, preferences and voice controls
Exec=/usr/bin/python3 "{script}" chat
Icon={script.parent}/assets/alpha7-metal.png
Terminal=false
Categories=Utility;
StartupWMClass=alpha-assistant
X-Alpha-Launcher=true
''')
    print(path)


def install(remove=False):
    settings = Gio.Settings.new(BASE)
    current = settings.get_strv(KEY)
    rest = [p for p in current if p not in {f'{PREFIX}{cmd}/' for cmd in COMMANDS}]
    if not remove:
        bindings = {binding.lower() for _, binding in COMMANDS.values()}
        for path in rest:
            existing = shortcut(path).get_string('binding').lower().replace('<mod1>', '<alt>')
            if existing in bindings:
                raise SystemExit(f'Already bound to another shortcut: {existing}. Choose a different key in GNOME Settings.')
    script = Path(__file__).resolve().with_name('alpha.py')
    for cmd, (title, binding) in COMMANDS.items():
        path = f'{PREFIX}{cmd}/'
        item = shortcut(path)
        if remove:
            for key in ('name', 'binding', 'command'):
                item.reset(key)
        else:
            command = shlex.join(['/usr/bin/python3', str(script), cmd])
            for key, value in [('name', title), ('command', command), ('binding', binding)]:
                if not item.set_string(key, value):
                    raise SystemExit(f'GNOME rejected {key} for {cmd}.')
            rest.append(path)
            print(f'{binding}  {command}')
    if not settings.set_strv(KEY, rest):
        raise SystemExit('GNOME could not save custom shortcuts.')
    Gio.Settings.sync()
    if settings.get_strv(KEY) != rest:
        raise SystemExit('Shortcut settings did not persist.')
    launcher(script, remove)
    print('ALPHA shortcuts removed.' if remove else 'ALPHA shortcuts installed.')


if __name__ == '__main__':
    install('--remove' in sys.argv)
