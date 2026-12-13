"""GNOME integration test. Fake both audio devices and isolate the local conversation database."""

import os
from pathlib import Path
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
        for name, contents in [('pw-play', 'cat > "$ALPHA_TEST/spoken"'),
                               ('pw-record', '''if mkdir "$ALPHA_TEST/once" 2>/dev/null; then
    cat "$ALPHA_TEST/sample"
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
open(sys.argv[1],'wb').write(pcm + bytes(64000))
''', root / 'sample'], cwd=base, check=True)
        launch = ['/usr/bin/python3', str(base / 'alpha.py')]

        def command(cmd):
            return subprocess.check_output([*launch, cmd], env=env, timeout=8, text=True).strip()

        assert command('mute') == 'Off'
        proc = subprocess.Popen([*launch, 'toggle'], env=env)
        try:
            # Wait for the test output, with a bounded timeout for model loading.
            end = time.monotonic() + 35
            while time.monotonic() < end and proc.poll() is None:
                if (root / 'spoken').exists() and (root / 'spoken').stat().st_size and command('status') == 'Listening':
                    break
                time.sleep(0.15)
            else:
                raise RuntimeError('Synthetic conversation failed')
            print('Transcribed question, generated local voice, returned to listening.')
            assert command('mute') == 'Muted'
            assert command('mute') == 'Listening'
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
