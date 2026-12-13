#!/usr/bin/python3
"""Command entry point. GNOME owns the shortcuts, ALPHA exists only during a session."""

import argparse
import fcntl
import os
from pathlib import Path
import socket
import sys


def main():
    parser = argparse.ArgumentParser(description='ALPHA ASSISTANT')
    parser.add_argument('command', nargs='?', default='toggle',
                        choices=['toggle', 'mute', 'mute-voice', 'stop', 'start', 'status', 'start-muted',
                                 'chat', 'history', 'tasks', 'memory', 'settings', 'screen', 'cancel', 'dictate'])
    args = parser.parse_args()
    os.umask(0o077)
    home = Path.home()
    os.environ['PATH'] = os.pathsep.join([os.environ['PATH'], str(home / '.opencode/bin'),
                                         str(home / '.local/bin')])
    runtime = Path(os.environ['XDG_RUNTIME_DIR']) / 'alpha-assistant'
    runtime.mkdir(mode=0o700, exist_ok=True)
    address = str(runtime / 'control.sock')
    with (runtime / 'lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            with socket.socket(socket.AF_UNIX) as client:
                client.settimeout(5)
                client.connect(address)
                client.sendall(args.command.encode())
                print(client.recv(128).decode())
            return
        if args.command in ('mute', 'mute-voice', 'stop', 'status', 'cancel'):
            print('Off')
            return
        Path(address).unlink(missing_ok=True)
        with socket.socket(socket.AF_UNIX) as server:
            server.bind(address)
            server.listen(5)
            try:
                # GNOME's Wayland protocol leaves top-level placement to Mutter.
                if os.environ.get('DISPLAY'):
                    os.environ.setdefault('GDK_BACKEND', 'x11,wayland')
                from window import Assistant
                Assistant(server, args.command == 'start-muted').run(args.command)
            finally:
                Path(address).unlink(missing_ok=True)


if __name__ == '__main__':
    sys.exit(main())
