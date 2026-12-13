"""Optional CPU language packs. Weights stay in the user's data directory."""

import functools
import hashlib
import json
import os
import subprocess
import sys
import unicodedata

from history import DATA

PACKS = {
    'kmr': ('computeram/badini-w2v-bert-normalized',
            'OpenVoiceOS-Model-Exports/vits-kmr_arab-mms-graphemes'),
    'ckb': ('RevgeAI/vekol-stt-ckb-base', 'RevgeAI/vekol-tts-ckb-edge'),
}


def download(code):
    from concurrent.futures import ThreadPoolExecutor
    import urllib.request
    tasks = []
    for folder, repo in zip(('recognizer','voice'), PACKS[code]):
        dest = DATA/'languages'/code/folder
        dest.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen('https://huggingface.co/api/models/'+repo+'?blobs=true', timeout=30) as response:
            metadata = json.load(response)
        for item in metadata['siblings']:
            name = item['rfilename']
            if '/' in name or not (name.endswith(('.json','.safetensors')) or name in ('merges.txt','model.onnx','NOTICE','README.md')):
                continue
            tasks.append((dest/name, f"https://huggingface.co/{repo}/resolve/{metadata['sha']}/{name}", item))

    def fetch(pair):
        path, url, item = pair
        if path.exists() and path.stat().st_size == item['size']:
            return
        partial = path.with_name(path.name+'.part')
        subprocess.run(['curl','-fsSL','--retry','4','--retry-all-errors','--connect-timeout','20','--speed-time','120','--speed-limit','256',
                        '--continue-at','-','--output',str(partial),url],check=True)
        if partial.stat().st_size != item['size']:
            raise ValueError('Incomplete download. Run the installer again to resume.')
        if 'lfs' in item:
            with partial.open('rb') as f:
                if hashlib.file_digest(f, 'sha256').hexdigest() != item['lfs']['sha256']:
                    partial.unlink()
                    raise ValueError('Model checksum mismatch. Retry the download.')
        partial.replace(path)
        print(path.name, path.stat().st_size, flush=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(fetch, tasks))


@functools.lru_cache(maxsize=1)
def recognize_model(code):
    import torch
    from transformers import Wav2Vec2BertProcessor, Wav2Vec2BertForCTC, WhisperProcessor, WhisperForConditionalGeneration
    torch.set_num_threads(min(6,os.cpu_count() or 2))
    path = DATA/'languages'/code/'recognizer'
    processor, model = ((Wav2Vec2BertProcessor,Wav2Vec2BertForCTC) if code == 'kmr' else
                        (WhisperProcessor,WhisperForConditionalGeneration))
    return processor.from_pretrained(path,local_files_only=True), model.from_pretrained(path,local_files_only=True).eval()


def recognize(code, samples):
    import torch
    processor, model = recognize_model(code)
    inputs = processor(samples, sampling_rate=16000, return_tensors='pt')
    with torch.inference_mode():
        if code == 'kmr':
            tokens = model(**inputs).logits.argmax(-1)
        else:
            # Vekol's Sorani fine-tune uses Whisper's Persian token.
            tokens = model.generate(inputs.input_features, language='fa',task='transcribe',max_new_tokens=210)
    return processor.batch_decode(tokens,skip_special_tokens=True)[0].strip()


@functools.lru_cache(maxsize=1)
def local_voice(code):
    import onnxruntime as ort
    folder = DATA/'languages'/code/'voice'
    config = json.loads((folder/('config.json' if code == 'kmr' else 'model.onnx.json')).read_text())
    return ort.InferenceSession(str(folder/'model.onnx'),providers=['CPUExecutionProvider']),config


def speak(code, text, speed=100):
    import numpy as np
    session, config = local_voice(code)
    alphabet = config['phoneme_id_map']
    if code == 'kmr':
        text = text.translate(str.maketrans('کيى','كیی'))
        ids = [0]
        for char in text:
            if char in alphabet:
                ids.extend((alphabet[char],0))
    else:
        text = unicodedata.normalize('NFD',text.translate(str.maketrans('كيىة','کییە')))
        ids = [alphabet['^'][0],alphabet['_'][0]]
        for char in text:
            if char in alphabet:
                ids.extend((alphabet[char][0],alphabet['_'][0]))
        ids.append(alphabet['$'][0])
    inputs = np.asarray([ids],dtype=np.int64)
    lengths = np.array([len(ids)],dtype=np.int64)
    if code == 'kmr':
        params = {'x':inputs, 'x_length':lengths, 'noise_scale':np.array([.667],dtype=np.float32),
                  'length_scale':np.array([100/speed],dtype=np.float32), 'noise_scale_w':np.array([.8],dtype=np.float32)}
    else:
        params = {'input':inputs, 'input_lengths':lengths, 'sid':np.array([0],dtype=np.int64),
                  'scales':np.array([.667,100/speed,.35],dtype=np.float32)}
    audio = session.run(None,{item.name: params[item.name] for item in session.get_inputs()})[0].reshape(-1)
    return config['audio']['sample_rate'], (audio * 30000/max(float(np.abs(audio).max()),1e-6)).astype('<i2').tobytes()


def serve():
    """Read bounded PCM messages in the optional PyTorch environment."""
    import numpy as np
    for line in sys.stdin.buffer:
        code, size = line.decode().split()
        size = int(size)
        if code not in PACKS or not 0 < size <= 1024000:
            raise ValueError('Invalid audio request')
        data = sys.stdin.buffer.read(size)
        try:
            samples = np.frombuffer(data, '<i2').astype(np.float32) / 32768
            result = {'text': recognize(code, samples)}
        except Exception as error:
            print(error, file=sys.stderr)
            result = {'error': 'Check your Kurdish recognition pack in Voice settings.'}
        print(json.dumps(result), flush=True)


if __name__ == '__main__' and '--serve' in sys.argv:
    serve()
elif __name__ == '__main__':
    for code in sys.argv[1:]:
        download(code)
