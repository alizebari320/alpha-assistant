"""Local audio worker. Its only inputs are commands on stdin and a live PipeWire stream."""

import collections
import functools
from concurrent.futures import ThreadPoolExecutor
import io
import json
import os
from pathlib import Path
import re
import selectors
import subprocess
import sys
import threading
import time
import wave

import numpy as np
import webrtcvad
from faster_whisper import WhisperModel
from huggingface_hub import hf_hub_download
from piper_tts import PiperVoice, SynthesisConfig

import language_packs
from history import DATA
from preferences import LANGUAGES, VOICES
from voice_text import junk, unfinished, interrupted

RATE = 16000
FRAME = 960  # 30 ms, mono, signed 16-bit PCM


def install_voice(name):
    if name not in VOICES:
        raise SystemExit('Choose a voice from ' + ', '.join(VOICES))
    folder = DATA / 'voices'
    folder.mkdir(parents=True, exist_ok=True)
    file = VOICES[name]
    for suffix in ('.json', ''):
        path = folder / (Path(file).name + suffix)
        if path.exists():
            continue
        partial = path.with_name(path.name + '.part')
        subprocess.run(['curl', '-fsSL', '--retry', '4', '--retry-all-errors', '--connect-timeout', '20',
                        '--speed-time', '120', '--speed-limit', '256', '--continue-at', '-', '-o', str(partial),
                        'https://huggingface.co/rhasspy/piper-voices/resolve/main/' + file + suffix], check=True)
        partial.replace(path)
    print(name, load_voice(name).config.sample_rate, 'Hz', flush=True)


@functools.lru_cache(maxsize=2)
def load_voice(name, download=False):
    file = VOICES[name]
    path = DATA / 'voices' / Path(file).name
    if not path.exists():
        for suffix in ('.json', ''):
            path = hf_hub_download('rhasspy/piper-voices', file + suffix, local_files_only=not download)
    return PiperVoice.load(path)


def models(download=False):
    local = not download
    recognizer = WhisperModel('small', device='cpu', compute_type='int8',
                              cpu_threads=min(os.cpu_count() or 2, 6), local_files_only=local)
    return recognizer, load_voice('LJ', download)


def synthesize(voice, text, speed=100):
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as output:
        voice.synthesize_wav(text, output, SynthesisConfig(length_scale=100 / speed))
    buf.seek(0)
    with wave.open(buf, 'rb') as audio:
        return audio.getframerate(), audio.readframes(audio.getnframes())


def render(text, options):
    code = LANGUAGES[options.get('language', 'English')]
    speed = options.get('speed', 100)
    name = options.get('voice', 'LJ')
    if re.search(r'[\u0600-\u06ff]', text):
        if code in language_packs.PACKS:
            return language_packs.speak(code, text, speed)
        name = 'Kareem'
    elif name == 'Kareem' and code != 'ar':
        name = 'LJ'
    return synthesize(load_voice(name), text, speed)


class Kurdish:
    """Only start the optional CPU worker when its language is selected."""
    proc = None

    def decode(self, code, data):
        if not (DATA / 'languages' / code / 'recognizer/model.safetensors').exists():
            raise ValueError('Install the selected language pack in Voice settings.')
        if not self.proc or self.proc.poll() is not None:
            self.proc = subprocess.Popen([DATA / 'kurdish-venv/bin/python', language_packs.__file__, '--serve'],
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.proc.stdin.write(f'{code} {len(data)}\n'.encode() + data)
        self.proc.stdin.flush()
        result = json.loads(self.proc.stdout.readline())
        if 'error' in result:
            raise ValueError(result['error'])
        return result['text']

    def close(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            self.proc.wait(timeout=3)


kurdish = Kurdish()


def transcript(model, data, code='en', preview=False, wake=False):
    if code in language_packs.PACKS:
        return kurdish.decode(code, data)
    if wake:
        data += bytes(12000)
    samples = np.frombuffer(data, np.int16).astype(np.float32) / 32768
    segments, _ = model.transcribe(samples, language=None if code == 'auto' else code,
                                   beam_size=1 if preview or wake else 2, hotwords='Alpha' if wake else None,
                                   condition_on_previous_text=False, without_timestamps=True)
    text = ' '.join(s.text.strip() for s in segments if s.no_speech_prob < 0.72).strip()
    return '' if junk(text) else text


class Utterance:
    """WebRTC VAD with a 360 ms pre-roll and a pause at the end of a sentence."""

    def __init__(self, pause=840):
        self.pause = round(pause / 30)
        self.vad = webrtcvad.Vad(2)
        self.recent = collections.deque(maxlen=12)
        self.frames = []
        self.quiet = 0

    def feed(self, frame):
        voiced = self.vad.is_speech(frame, RATE)
        if not self.frames:
            self.recent.append((frame, voiced))
            if sum(v for _, v in self.recent) >= 6:
                self.frames = [f for f, _ in self.recent]
            return
        self.frames.append(frame)
        self.quiet = 0 if voiced else self.quiet + 1
        if self.quiet >= self.pause or len(self.frames) >= 960:
            return b''.join(self.frames)

    def finish(self, tail):
        # The mic can be muted before VAD sees a closing pause. Never transcribe
        # an idle pre-roll. Keep the last partial frame on an active utterance.
        if not self.frames:
            return b''
        return b''.join(self.frames) + tail[:len(tail) // 2 * 2] + bytes(RATE // 2)


def emit(event, token=0, **fields):
    print(json.dumps(dict(event=event, token=token, **fields)), flush=True)


def run():
    model, _ = models()
    io_events = selectors.DefaultSelector()
    io_events.register(sys.stdin, selectors.EVENT_READ)
    mic = None
    player = None
    synthesis = None
    renderer = ThreadPoolExecutor(max_workers=1)
    decoder = ThreadPoolExecutor(max_workers=1)
    voice_muted = threading.Event()
    token = 0
    commands = b''
    pending = ''
    until = 0
    options = {}
    monitoring = woke = False
    preview = final = None
    last_preview = 0
    forced = False
    utterance = Utterance()
    buf = b''

    def start_mic():
        nonlocal mic, utterance, buf, last_preview
        utterance = Utterance(360 if monitoring else options.get('pause', 840))
        last_preview = 0
        buf = b''
        mic = subprocess.Popen(['pw-record', '--raw', '--latency=30ms', '--format=s16',
                                '--rate=16000', '--channels=1', '-'],
                               stdout=subprocess.PIPE, stdin=subprocess.DEVNULL)
        io_events.register(mic.stdout, selectors.EVENT_READ)

    def stop_mic():
        nonlocal mic, preview
        if preview:
            preview.cancel()
            preview = None
        if mic:
            io_events.unregister(mic.stdout)
            mic.terminate()
            mic.wait(timeout=2)
            mic.stdout.close()
            mic = None

    def stop_player():
        nonlocal player, synthesis
        if synthesis:
            synthesis.cancel()
            synthesis = None
        if player:
            if player.poll() is None:
                player.terminate()
            player.wait(timeout=2)
            player = None

    def decode(data, partial=False):
        code = 'en' if monitoring else LANGUAGES[options.get('language', 'English')]
        return decoder.submit(transcript, model, data, code, partial, monitoring or woke)

    def finish(data):
        nonlocal final, pending
        stop_mic()
        if data:
            if not monitoring:
                emit('decoding', token)
            final = decode(data)
        else:
            emit('text', token, text=pending)
            pending = ''

    emit('ready')
    try:
        while True:
            if (preview and preview.done()) or (final and final.done()):
                partial = bool(preview)
                future = preview or final
                preview = final = None
                try:
                    text = future.result()
                except Exception as error:
                    stop_mic()
                    stop_player()
                    pending = ''
                    emit('error', token, text=str(error)[:180] or 'Recognition failed. Check Voice settings.')
                    continue
                if monitoring:
                    follow = interrupted(text)
                    if follow is not None:
                        stop_player()
                        monitoring = False
                        emit('interrupted', token)
                        if partial:
                            # Retain the original audio to capture words spoken after Alpha.
                            utterance.pause = round(options.get('pause', 840) / 30)
                            woke = True
                            emit('capturing', token)
                        elif follow:
                            emit('text', token, text=follow)
                        else:
                            start_mic()
                    elif not partial:
                        start_mic()
                elif partial:
                    if text:
                        emit('partial', token, text=' '.join(filter(None, [pending, text])))
                else:
                    text = ' '.join(filter(None, [pending, text]))
                    if woke:
                        follow = interrupted(text)
                        if follow is not None:
                            text = follow
                        woke = False
                    if not forced and (not text or (not pending and unfinished(text))):
                        pending, until = text, time.monotonic() + .85
                        start_mic()
                        emit('listening', token)
                    else:
                        pending = ''
                        emit('text', token, text=text)
            if player and player.poll() is not None:
                ok = player.returncode == 0
                stop_mic()
                stop_player()
                monitoring = False
                final = None
                emit('spoken', token, ok=ok)
            if mic and pending and time.monotonic() >= until and not utterance.frames:
                stop_mic()
                emit('text', token, text=pending)
                pending = ''
            # A mute command takes precedence over any new microphone frames.
            events = io_events.select(0.02 if synthesis else 0.05)
            for key, _ in sorted(events, key=lambda item: item[0].fileobj is not sys.stdin):
                if key.fileobj is sys.stdin:
                    part = os.read(key.fd, 8192)
                    if not part:
                        return
                    commands += part
                    while b'\n' in commands:
                        line, commands = commands.split(b'\n', 1)
                        req = json.loads(line)
                        if req['cmd'] == 'monitor':
                            if player or synthesis:
                                stop_mic()
                                final = None
                                monitoring = req['enabled']
                                if monitoring:
                                    start_mic()
                            continue
                        if req['cmd'] == 'voice':
                            if req['muted']:
                                voice_muted.set()
                            else:
                                voice_muted.clear()
                            continue
                        if req['cmd'] == 'finish':
                            # Keep the same turn token. A completed transcript may
                            # already be travelling to the window when Alt+Z lands.
                            if token == req['token']:
                                forced = True
                                if mic:
                                    finish(utterance.finish(buf))
                            continue
                        token = req['token']
                        options = req.get('options', {})
                        stop_mic()
                        stop_player()
                        if final:
                            final.cancel()
                            final = None
                        forced = monitoring = woke = False
                        pending = ''
                        if req['cmd'] == 'listen':
                            start_mic()
                            emit('listening', token)
                        elif req['cmd'] == 'speak':
                            voice_muted.clear()
                            monitoring = req.get('monitor', False)
                            if monitoring:
                                start_mic()
                            synthesis = renderer.submit(render, req['text'], options)
                        else:
                            emit('paused', token)
                elif mic and key.fileobj is mic.stdout:
                    chunk = os.read(key.fd, FRAME * 8)
                    if not chunk:
                        stop_mic()
                        stop_player()
                        pending = ''
                        emit('error', token, text='Microphone unavailable. Check Sound settings and retry.')
                        continue
                    buf += chunk
                    while len(buf) >= FRAME:
                        frame, buf = buf[:FRAME], buf[FRAME:]
                        if len(utterance.frames) % 4 == 1:
                            level = float(np.abs(np.frombuffer(frame, np.int16).astype(float)).mean())
                            emit('level', token, value=min(1, level / 1600))
                        was_active = bool(utterance.frames)
                        data = utterance.feed(frame)
                        if data:
                            finish(data)
                            break
                        if not was_active and utterance.frames and not monitoring:
                            emit('capturing', token)
                        if (not preview and (monitoring or options.get('live', True)) and
                                len(utterance.frames) - last_preview >= (19 if monitoring else 32) and
                                utterance.quiet < 5):
                            last_preview = len(utterance.frames)
                            preview = decode(b''.join(utterance.frames), True)
            if synthesis and synthesis.done():
                try:
                    rate, sound = synthesis.result()
                except Exception as error:
                    print(error, file=sys.stderr)
                    stop_mic()
                    stop_player()
                    emit('spoken', token, ok=False, text='Voice unavailable. Check the language and installed voices.')
                    continue
                synthesis = None
                player = subprocess.Popen(['pw-play', '--raw', '--latency=30ms', '--format=s16',
                                           f'--rate={rate}', '--channels=1', '-'],
                                          stdin=subprocess.PIPE, stdout=subprocess.DEVNULL)
                threading.Thread(target=play, args=(player.stdin, sound, rate, voice_muted), daemon=True).start()
    finally:
        stop_mic()
        stop_player()
        renderer.shutdown(wait=False, cancel_futures=True)
        decoder.shutdown(wait=False, cancel_futures=True)
        kurdish.close()


def play(pipe, sound, rate, muted):
    # Pace mono s16 audio in 20 ms slices. A full pipe of pre-written speech
    # would continue playing after mute. Silence advances the same timeline.
    size = 2 * (rate // 50)
    silence = bytes(size)
    started = time.monotonic()
    try:
        with pipe:
            for offset in range(0, len(sound), size):
                delay = started + offset / (2 * rate) - time.monotonic()
                if delay > 0:
                    time.sleep(delay)
                chunk = sound[offset:offset + size]
                pipe.write(silence[:len(chunk)] if muted.is_set() else chunk)
                pipe.flush()
    except BrokenPipeError:
        pass


if __name__ == '__main__':
    if '--voices' in sys.argv:
        for name in sys.argv[2:]:
            install_voice(name)
    elif '--prepare' in sys.argv:
        models(download=True)
        print('Whisper and Piper ready.')
    else:
        run()
