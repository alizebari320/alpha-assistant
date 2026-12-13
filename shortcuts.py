"""Install or remove ALPHA's GNOME custom shortcuts."""

import shlex
import sys
from pathlib import Path

from gi.repository import Gio

BASE = 'org.gnome.settings-daemon.plugins.media-keys'
KEY = 'custom-keybindings'
PREFIX = '/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/alpha-assistant-'
COMMANDS = {'toggle': ('ALPHA ASSISTANT · On / off', '<Alt>a'),
            'mute': ('ALPHA ASSISTANT · Mute / unmute microphone', '<Alt>z'),
            'mute-voice': ('ALPHA ASSISTANT · Mute / unmute voice', '<Alt>x')}


def shortcut(path):
    return Gio.Settings.new_with_path(BASE + '.custom-keybinding', path)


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
    print('ALPHA shortcuts removed.' if remove else 'ALPHA shortcuts installed.')


if __name__ == '__main__':
    install('--remove' in sys.argv)
