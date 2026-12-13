"""GNOME integration test. Fake both audio devices and isolate the local conversation database."""

import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import time


def test_session():
    base = Path(__file__).resolve().parent
    data = Path(os.getenv('XDG_DATA_HOME', Path.home() / '.local/share')) / 'alpha-assistant'
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        fake = root / 'alpha-assistant'
        fake.mkdir()
        (fake / 'venv').symlink_to(data / 'venv')
        run_dir = root / 'runtime'
        run_dir.mkdir(mode=0o700)
        # Use the desktop's Wayland socket in this test's private runtime directory.
        display = os.getenv('WAYLAND_DISPLAY')
        if display and not display.startswith('/'):
            (run_dir / display).symlink_to(Path(os.environ['XDG_RUNTIME_DIR']) / display)
        env = dict(os.environ, PATH=tmp + ':' + os.environ['PATH'], XDG_DATA_HOME=tmp,
                   XDG_RUNTIME_DIR=str(run_dir), ALPHA_TEST=tmp)
        for name, contents in [('pw-play', '''echo play >> "$ALPHA_TEST/players"
cat >> "$ALPHA_TEST/spoken"'''),
                               ('pw-record', '''echo record >> "$ALPHA_TEST/recorders"
if mkdir "$ALPHA_TEST/once" 2>/dev/null; then
    cat "$ALPHA_TEST/sample"
    touch "$ALPHA_TEST/ready-to-mute"
    # The first prompt has no trailing silence. A second question must not get in.
    sleep 1
    cat "$ALPHA_TEST/sample"
    head -c 64000 /dev/zero
elif mkdir "$ALPHA_TEST/twice" 2>/dev/null; then
    cat "$ALPHA_TEST/sample"
    head -c 64000 /dev/zero
fi
exec sleep 60''')]:
            path = root / name
            path.write_text('#!/bin/sh\n' + contents + '\n')
            path.chmod(0o700)
        # A local question bypasses the model. No audio leaves the temporary folder.
        subprocess.run([data / 'venv/bin/python', '-c', '''
from speech import models, synthesize
import sys, subprocess
_, voice = models()
rate, raw = synthesize(voice, 'What time is it?')
pcm = subprocess.check_output(['ffmpeg','-v','error','-f','s16le','-ar',str(rate),'-i','pipe:0','-ar','16000','-f','s16le','pipe:1'],input=raw)
open(sys.argv[1],'wb').write(pcm)
''', root / 'sample'], cwd=base, check=True)
        launch = ['/usr/bin/python3', str(base / 'alpha.py')]

        def command(cmd):
            return subprocess.check_output([*launch, cmd], env=env, timeout=8, text=True).strip()

        assert command('mute') == command('mute-voice') == 'Off'
        proc = subprocess.Popen([*launch, 'toggle'], env=env)

        def wait_for(condition, message, seconds=12):
            end = time.monotonic() + seconds
            while time.monotonic() < end and proc.poll() is None:
                if condition():
                    return
                time.sleep(0.03)
            raise RuntimeError(message)

        spoken = root / 'spoken'
        recorders = root / 'recorders'
        try:
            wait_for((root / 'ready-to-mute').exists, 'No synthetic microphone', 30)
            assert command('mute') == 'Muted'
            wait_for(lambda: spoken.exists() and spoken.stat().st_size > 4000, 'Lost the pre-mute prompt')
            assert command('mute-voice') == 'Muted · Voice muted'
            start = spoken.stat().st_size + 1800
            wait_for(lambda: spoken.stat().st_size >= start + 6000, 'Playback stopped during voice mute')
            assert not any(spoken.read_bytes()[start:start+6000]), 'Voice audio leaked while muted'
            assert command('mute-voice') == 'Muted'
            resume = spoken.stat().st_size
            wait_for(lambda: any(spoken.read_bytes()[resume:]), 'Did not unmute mid-answer')
            assert recorders.read_text().splitlines() == ['record']
            with sqlite3.connect(fake / 'history.sqlite3') as db:
                assert db.execute('SELECT question FROM turns').fetchall() == [('What time is it?',)]
                print('Alt+Z sent only the pre-mute question. Alt+X silenced and resumed the same reply.')
                assert command('mute-voice') == 'Muted · Voice muted'
                command('mute')
                wait_for(lambda: db.execute('SELECT count(*) FROM turns').fetchone()[0] == 2,
                         'Muted voice prevented the next response')
                wait_for(lambda: command('status') == 'Listening · Voice muted', 'Mic did not restart')
                assert (root / 'players').read_text().splitlines() == ['play']
                assert command('mute-voice') == 'Listening'
                assert command('mute') == 'Muted'
                command('mute')
                wait_for(lambda: command('status') == 'Listening', 'Quick unmute lost the mic')
                assert db.execute('SELECT count(*) FROM turns').fetchone()[0] == 2
                print('Text-only replies, independent microphone and silent cutoff passed.')
            assert command('toggle') == 'Off'
            assert proc.wait(timeout=6) == 0
            assert command('status') == 'Off'
            print('Mute, resume and full shutdown passed.')
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=6)


if __name__ == '__main__':
    test_session()
