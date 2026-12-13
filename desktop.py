"""GNOME actions. All parameters arrive as data. Only an approved terminal action uses a shell."""

import os
import shutil
import subprocess
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse

from gi.repository import Gio, GLib

ROOTS = tuple((Path.home() / name).resolve() for name in ('Projects', 'Documents', 'Downloads'))
MEDIA = {'play', 'pause', 'play-pause', 'next', 'previous', 'stop'}
KEYS = {'back': (56, 105), 'forward': (56, 106), 'next tab': (29, 15),
        'new tab': (29, 20), 'close tab': (29, 17), 'scroll down': (109,),
        'scroll up': (104,), 'refresh': (29, 19), 'undo': (29, 44), 'copy': (29, 46),
        'paste': (29, 47), 'select all': (29, 30), 'enter': (28,), 'escape': (1,)}
ALIASES = {'files': 'nautilus', 'calculator': 'gnome-calculator', 'vs code': 'code',
           'visual studio code': 'code', 'settings': 'gnome-control-center',
           'chrome': 'google-chrome', 'google chrome': 'google-chrome',
           'text editor': 'gnome-text-editor', 'terminal': 'ptyxis'}


def local_path(value, approve):
    raw = Path(value).expanduser()
    if not raw.is_absolute():
        raw = (Path.home() if raw.parts and raw.parts[0] in {'Projects', 'Documents', 'Downloads'}
               else ROOTS[0]) / raw
    path = raw.resolve()
    if not any(path.is_relative_to(root) for root in ROOTS):
        approve('Access outside your selected folders?', str(path))
    return path


def find_files(query):
    terms = query.casefold().split()
    matches = []
    for root in ROOTS:
        for folder, dirs, names in os.walk(root, followlinks=False):
            dirs[:] = [d for d in dirs if not d.startswith('.') and d not in
                       {'node_modules', '__pycache__', 'target', 'venv'}]
            for name in names + dirs:
                if name.startswith('.') or not all(term in name.casefold() for term in terms):
                    continue
                item = Path(folder) / name
                if not item.is_symlink():
                    matches.append('~/' + str(item.relative_to(Path.home())) if item.is_relative_to(Path.home()) else str(item))
                if len(matches) == 20:
                    return matches
    return matches


def checked(args, **kwargs):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=25, **kwargs).stdout.decode(errors='replace')


def installed_app(name):
    name = name.strip().casefold()
    if name in {'browser', 'web browser'}:
        app = Gio.AppInfo.get_default_for_uri_scheme('https')
    else:
        names = {name, ALIASES.get(name, name)}
        app = next((a for a in Gio.AppInfo.get_all() if a.should_show() and
                    (a.get_display_name().casefold() in names or
                     Path(a.get_executable() or '').name.casefold() in names)), None)
    return app


def launch(name):
    app = installed_app(name)
    if not app:
        raise ValueError(f'No installed desktop app matches “{name}”. Try the name in Activities.')
    if not app.launch([], None):
        raise ValueError('The desktop could not launch that app.')
    return 'Opened ' + app.get_display_name() + '.'


def screen_text():
    """Request a user-selected screenshot via the desktop portal. OCR stays local."""
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    name = 'org.freedesktop.portal.Desktop'
    base = '/org/freedesktop/portal/desktop'
    token = 'alpha' + uuid.uuid4().hex
    sender = bus.get_unique_name()[1:].replace('.', '_')
    handle = f'{base}/request/{sender}/{token}'
    loop = GLib.MainLoop()
    result = {}

    def response(_bus, _sender, _path, _interface, _signal, params):
        code, values = params.unpack()
        if code == 0:
            result.update(values)
        loop.quit()

    sub = bus.signal_subscribe(name, 'org.freedesktop.portal.Request', 'Response', handle,
                               None, Gio.DBusSignalFlags.NONE, response)
    try:
        opts = {'interactive': GLib.Variant('b', True), 'handle_token': GLib.Variant('s', token)}
        bus.call_sync(name, base, 'org.freedesktop.portal.Screenshot', 'Screenshot',
                      GLib.Variant('(sa{sv})', ('', opts)), None, Gio.DBusCallFlags.NONE, 8000, None)
        GLib.timeout_add_seconds(90, loop.quit)
        loop.run()
    finally:
        bus.signal_unsubscribe(sub)
    if not result.get('uri'):
        raise ValueError('Screen selection cancelled.')
    path = Gio.File.new_for_uri(result['uri']).get_path()
    if not path:
        raise ValueError('The screenshot is unavailable.')
    return checked(['tesseract', path, 'stdout', '-l', 'eng'])[:10000]


def click(label):
    """Use a named accessibility action instead of guessing screen coordinates."""
    import gi
    gi.require_version('Atspi', '2.0')
    from gi.repository import Atspi
    Atspi.set_timeout(500, 1000)
    matches = []
    desktop = Atspi.get_desktop(0)
    for idx in range(desktop.get_child_count()):
        try:
            app = desktop.get_child_at_index(idx)
            windows = (app.get_child_at_index(i) for i in range(app.get_child_count()))
            todo = [w for w in windows if w and w.get_state_set().contains(Atspi.StateType.ACTIVE)]
            for _ in range(2500):
                if not todo:
                    break
                node = todo.pop()
                if node and node.get_state_set().contains(Atspi.StateType.SHOWING):
                    if (node.get_name() or '').casefold() == label.casefold():
                        for i in range(node.get_n_actions()):
                            if node.get_action_name(i).lower() in {'click', 'press', 'activate', 'jump'}:
                                matches.append((node, i))
                                break
                    todo.extend(node.get_child_at_index(i) for i in range(min(node.get_child_count(), 250)))
        except GLib.Error:
            continue
    if len(matches) != 1:
        raise ValueError('I need one visible control with that exact label. Check that the app exposes accessibility controls.')
    if not matches[0][0].do_action(matches[0][1]):
        raise ValueError('The app declined that click.')
    return f'Activated {label}.'


def perform(action, approve):
    kind = action['action']
    value = action.get('value', '').strip()
    if not value and kind not in {'screen', 'selection', 'clipboard'}:
        raise ValueError('Please specify a target for this action.')
    if kind == 'app':
        return launch(value)
    if kind == 'url':
        url = urlparse(value)
        if url.scheme not in {'https', 'http'} or not url.hostname or url.username:
            raise ValueError('Only ordinary web links can be opened.')
        if url.scheme != 'https' or url.query or url.path not in ('', '/') or url.fragment:
            approve('Open this link?', value)
        Gio.AppInfo.launch_default_for_uri(value, None)
        return f'Opened {url.hostname}.'
    if kind == 'media' and value in MEDIA:
        checked(['playerctl', value])
        return f'Media control applied. {value}.'
    if kind == 'volume':
        if value in ('mute', 'unmute'):
            checked(['wpctl', 'set-mute', '@DEFAULT_AUDIO_SINK@', '1' if value == 'mute' else '0'])
            return 'Speakers muted.' if value == 'mute' else 'Speakers unmuted.'
        amount = int(value.rstrip('%'))
        if not 0 <= amount <= 100:
            raise ValueError('Choose a volume from 0 to 100.')
        checked(['wpctl', 'set-volume', '@DEFAULT_AUDIO_SINK@', f'{amount}%'])
        return f'Volume set to {amount} percent.'
    if kind == 'find':
        items = find_files(value)
        return (f'Found {len(items)} matches.\n' + '\n'.join(items)) if items else 'No matching files found.'
    if kind in {'folder', 'read', 'write'}:
        path = local_path(value, approve)
        if kind == 'folder':
            if not path.is_dir():
                raise ValueError('That folder does not exist.')
            Gio.AppInfo.launch_default_for_uri(path.as_uri(), None)
            return f'Opened {path.name}.'
        if kind == 'read':
            if not path.is_file():
                raise ValueError('Choose a regular text file.')
            with path.open(encoding='utf-8') as f:
                return f'{path}\n' + f.read(10000)
        body = action['text']
        approve('Replace this file?' if path.exists() else 'Create this file?', f'{path}\n\n{body}')
        if path.exists() and not path.is_file():
            raise ValueError('Choose a regular file.')
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding='utf-8')
        return f'Saved {path.name}.'
    if kind == 'terminal':
        cwd = local_path(action.get('cwd') or str(ROOTS[0]), approve)
        approve('Run this command with your user permissions?',
                f'Working folder  {cwd}\nThis command can access other folders and the network.\n\n{value}')
        env = {k: v for k, v in os.environ.items() if k in {
            'HOME', 'LANG', 'PATH', 'USER', 'DISPLAY', 'WAYLAND_DISPLAY', 'XDG_RUNTIME_DIR', 'DBUS_SESSION_BUS_ADDRESS'}}
        result = subprocess.run(['/bin/bash', '--noprofile', '--norc', '-c', value], cwd=cwd,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                env=env, timeout=90)
        return f'Command exited with status {result.returncode}.\n' + result.stdout[-8000:].decode(errors='replace')
    if kind in {'screen', 'selection', 'clipboard'}:
        approve(f'Read the {kind} for this request?', 'You can review the text before sharing it with the model.')
        if kind == 'screen':
            return screen_text()
        return checked(['wl-paste', '--no-newline', '--type', 'text'] +
                       (['--primary'] if kind == 'selection' else []))[:10000]
    if kind in {'type', 'key', 'click'}:
        if kind == 'key' and value not in KEYS:
            raise ValueError('That shortcut is unavailable.')
        approve(f'{kind.title()} in the focused app?', value + '\n\nFocus the target app before approving.')
        time.sleep(0.4)
        if kind == 'click':
            return click(value)
        if kind == 'type':
            if any(ord(c) < 32 or ord(c) > 126 for c in value) or not shutil.which('ydotool'):
                checked(['wl-copy'], input=value.encode())
                return 'Copied to the clipboard. Press Control V to paste.'
            checked(['ydotool', 'type', '--key-delay=4', '--key-hold=4', '--file=-'], input=value.encode())
            return 'Typed the text.'
        keys = KEYS[value]
        checked(['ydotool', 'key', *[f'{k}:1' for k in keys], *[f'{k}:0' for k in reversed(keys)]])
        return f'Pressed {value}.'
    raise ValueError('That action is unavailable. Try rephrasing the request.')
