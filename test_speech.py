"""End-to-end recognizer test using a paced synthetic microphone and a silent sink."""

import json
import os
from pathlib import Path
import queue
import subprocess
import tempfile
import threading

from history import DATA
from tasks import HERE, stop, write


def test_speech():
    python = DATA / 'venv/bin/python'
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        subprocess.run([python, '-c', '''
from speech import models,synthesize
import subprocess,sys
_,voice=models()
for name,text in [('sample','Please tell me what time it is in London today and tomorrow morning.'),
                  ('wake','Alpha, what time is it?')]:
    rate,raw=synthesize(voice,text)
    pcm=subprocess.check_output(['ffmpeg','-v','error','-f','s16le','-ar',str(rate),'-i','pipe:0','-ar','16000','-f','s16le','pipe:1'],input=raw)
    open(sys.argv[1]+'/'+name,'wb').write(pcm+bytes(64000))
''', root], cwd=HERE, check=True)
        record = root / 'pw-record'
        record.write_text('''#!/usr/bin/python3
import time,os,sys
from pathlib import Path
root=Path(os.environ['ALPHA_TEST'])
sample=root/('wake' if (root/'interrupt').exists() else 'sample')
with sample.open('rb') as f:
    while data:=f.read(960):
        sys.stdout.buffer.write(data)
        sys.stdout.buffer.flush()
        time.sleep(.03)
time.sleep(40)
''')
        play = root / 'pw-play'
        play.write_text('#!/bin/sh\nexec cat >/dev/null\n')
        for tool in (record, play):
            tool.chmod(0o700)
        env = dict(os.environ, PATH=tmp + ':' + os.environ['PATH'], ALPHA_TEST=tmp)
        proc = subprocess.Popen([python, HERE/'speech.py'], cwd=HERE, env=env, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, text=True, start_new_session=True)
        events = queue.Queue()
        def read():
            for line in proc.stdout:
                events.put(json.loads(line))
        threading.Thread(target=read,daemon=True).start()
        def until(target):
            while True:
                event = events.get(timeout=30)
                if event['event'] == target:
                    return event.get('text', '')
                if event['event'] in ('text', 'spoken', 'error'):
                    raise AssertionError(event)
        try:
            until('ready')
            write(proc, {'cmd':'listen','token':1,'options':{'pause':600}})
            print('Live partial', until('partial'))
            text = until('text')
            print('Auto-submit', text)
            assert 'london' in text.casefold()
            (root/'interrupt').touch()
            write(proc, {'cmd':'speak','token':2,'monitor':True,
                         'text':'I will read a long answer so you have time to interrupt me. ' * 4})
            until('interrupted')
            text = until('text')
            print('Interrupted, follow-up', text)
            assert 'time' in text.casefold()
        finally:
            stop(proc)
            proc.wait(timeout=5)
            proc.stdin.close()
            proc.stdout.close()


if __name__ == '__main__':
    test_speech()
