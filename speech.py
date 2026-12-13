"""Local audio worker. Its only inputs are commands on stdin and a live PipeWire stream."""

import collections
from concurrent.futures import ThreadPoolExecutor
import io
import json
import os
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
from piper_tts import PiperVoice

from voice_text import junk, unfinished

RATE = 16000
FRAME = 960  # 30 ms, mono, signed 16-bit PCM
VOICE = 'en/en_US/ljspeech/medium/en_US-ljspeech-medium.onnx'


def models(download=False):
    local = not download
    recognizer = WhisperModel('small', device='cpu', compute_type='int8',
                              cpu_threads=min(os.cpu_count() or 2, 6), local_files_only=local)
    for suffix in ['.json', '']:
        path = hf_hub_download('rhasspy/piper-voices', VOICE + suffix, local_files_only=local)
    return recognizer, PiperVoice.load(path)


def synthesize(voice, text):
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as output:
        voice.synthesize_wav(text, output)
    buf.seek(0)
    with wave.open(buf, 'rb') as audio:
        return audio.getframerate(), audio.readframes(audio.getnframes())


def transcript(model, data):
    samples = np.frombuffer(data, np.int16).astype(np.float32) / 32768
    segments, _ = model.transcribe(samples, language='en', beam_size=2,
                                   condition_on_previous_text=False, without_timestamps=True)
    text = ' '.join(s.text.strip() for s in segments if s.no_speech_prob < 0.72).strip()
    return '' if junk(text) else text


class Utterance:
    """WebRTC VAD with a 360 ms pre-roll and a pause at the end of a sentence."""

    def __init__(self):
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
        if self.quiet >= 28 or len(self.frames) >= 960:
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
    model, voice = models()
    io_events = selectors.DefaultSelector()
    io_events.register(sys.stdin, selectors.EVENT_READ)
    mic = None
    player = None
    synthesis = None
    renderer = ThreadPoolExecutor(max_workers=1)
    voice_muted = threading.Event()
    token = 0
    commands = b''
    pending = ''
    until = 0

    def stop_mic():
        nonlocal mic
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

    emit('ready')
    try:
        while True:
            if player and player.poll() is not None:
                ok = player.returncode == 0
                stop_player()
                emit('spoken', token, ok=ok)
            if pending and time.monotonic() >= until and not utterance.frames:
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
                        if req['cmd'] == 'voice':
                            if req['muted']:
                                voice_muted.set()
                            else:
                                voice_muted.clear()
                            continue
                        if req['cmd'] == 'finish':
                            # Keep the same turn token. A completed transcript may
                            # already be travelling to the window when Alt+Z lands.
                            if mic and token == req['token']:
                                stop_mic()
                                data = utterance.finish(buf)
                                if data:
                                    emit('decoding', token)
                                    pending = ' '.join(filter(None, [pending, transcript(model, data)]))
                                emit('text', token, text=pending)
                                pending = ''
                            continue
                        token = req['token']
                        stop_mic()
                        stop_player()
                        pending = ''
                        if req['cmd'] == 'listen':
                            utterance = Utterance()
                            buf = b''
                            mic = subprocess.Popen(['pw-record', '--raw', '--latency=30ms', '--format=s16',
                                                    '--rate=16000', '--channels=1', '-'],
                                                   stdout=subprocess.PIPE, stdin=subprocess.DEVNULL)
                            io_events.register(mic.stdout, selectors.EVENT_READ)
                            emit('listening', token)
                        elif req['cmd'] == 'speak':
                            voice_muted.clear()
                            synthesis = renderer.submit(synthesize, voice, req['text'])
                        else:
                            emit('paused', token)
                elif mic and key.fileobj is mic.stdout:
                    chunk = os.read(key.fd, FRAME * 8)
                    if not chunk:
                        stop_mic()
                        pending = ''
                        emit('error', token, text='Microphone unavailable. Check Sound settings and retry.')
                        continue
                    buf += chunk
                    while len(buf) >= FRAME:
                        frame, buf = buf[:FRAME], buf[FRAME:]
                        if len(utterance.frames) % 4 == 1:
                            level = float(np.abs(np.frombuffer(frame, np.int16).astype(float)).mean())
                            emit('level', token, value=min(1, level / 1600))
                        data = utterance.feed(frame)
                        if data:
                            emit('decoding', token)
                            text = ' '.join(filter(None, [pending, transcript(model, data)]))
                            utterance = Utterance()
                            if not text or (not pending and unfinished(text)):
                                pending, until = text, time.monotonic() + 0.85
                                emit('listening', token)
                                continue
                            stop_mic()
                            pending = ''
                            emit('text', token, text=text)
                            break
            if synthesis and synthesis.done():
                rate, sound = synthesis.result()
                synthesis = None
                player = subprocess.Popen(['pw-play', '--raw', '--latency=30ms', '--format=s16',
                                           f'--rate={rate}', '--channels=1', '-'],
                                          stdin=subprocess.PIPE, stdout=subprocess.DEVNULL)
                threading.Thread(target=play, args=(player.stdin, sound, rate, voice_muted), daemon=True).start()
    finally:
        stop_mic()
        stop_player()
        renderer.shutdown(wait=False, cancel_futures=True)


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
    if '--prepare' in sys.argv:
        models(download=True)
        print('Whisper and Piper ready.')
    else:
        run()
