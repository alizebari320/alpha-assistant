"""ALPHA's local preferences. OpenCode still owns its provider settings."""

import json
import os
import re
import tempfile
from pathlib import Path

from history import CONFIG

VOICES = {
    'LJ': 'en/en_US/ljspeech/medium/en_US-ljspeech-medium.onnx',
    'Amy': 'en/en_US/amy/medium/en_US-amy-medium.onnx',
    'Ryan': 'en/en_US/ryan/medium/en_US-ryan-medium.onnx',
    'Alan': 'en/en_GB/alan/medium/en_GB-alan-medium.onnx',
    'Kareem': 'ar/ar_JO/kareem/medium/ar_JO-kareem-medium.onnx',
}
PERSONAS = {
    'Professional': 'Be clear, professional and practical.',
    'Friendly': 'Be warm, friendly and lightly humorous.',
    'Confident': 'Be confident and witty with occasional gentle sarcasm.',
    'Direct': 'Answer in the fewest useful words. Skip greetings.',
    'Adaptive': 'Match the user’s tone and the situation.',
    'Custom': 'Follow the preferred communication style below.',
}
LANGUAGES = {'English': 'en', 'Arabic': 'ar', 'Badini Kurdish': 'kmr', 'Sorani Kurdish': 'ckb', 'Automatic': 'auto'}
OPTIONS = {
    'persona': list(PERSONAS), 'language': list(LANGUAGES), 'voice': list(VOICES),
    'position': ['Top center', 'Center', 'Bottom center', 'Bottom right'],
    'logo': ['Metallic', 'Original glow'], 'motion': ['Glow', 'Quiet', 'Still'],
    'theme': ['Carbon', 'Graphite', 'Midnight'], 'screen': ['On request', 'Ask during tasks', 'Live window'],
    'marker': ['Box', 'Ping'], 'interrupt': ['Say Alpha', 'Shortcut only'],
    'browser': ['Default', 'Firefox', 'Chrome'],
}
LIMITS = {'speed': (75, 140), 'pause': (450, 1800), 'parallel': (1, 4), 'font': (13, 20)}
DEFAULTS = {k: v[0] for k, v in OPTIONS.items()} | {
    'accent': '#ff8c00', 'font': 16, 'showMic': True, 'showSpeaker': True, 'showPrompt': True,
    'showReply': True, 'showProgress': True, 'showHistory': False, 'showStop': False,
    'showKeys': True, 'showVoice': False, 'showModel': False, 'showLogo': True,
    'showTasks': False, 'showClose': False, 'showSettings': False, 'showStatus': True,
    'startMuted': False, 'silent': False, 'live': True, 'speed': 100, 'pause': 840,
    'instructions': '', 'model': '', 'fast': '', 'routing': True, 'memory': True,
    'recall': True, 'project': 'Personal', 'parallel': 2, 'skills': True,
    'imageModel': '', 'videoModel': '', 'local': True, 'desktop': True,
    'github': True, 'google': True, 'social': True, 'instagram': True, 'media': True, 'office': True,
}


def configured_model():
    try:
        model = json.loads((CONFIG / 'opencode.json').read_text()).get('model')
        return model if isinstance(model, str) else ''
    except (OSError, ValueError, AttributeError):
        return ''


def defaults():
    prefs = DEFAULTS.copy()
    if configured_model().split('#')[0] == 'xingchi/gpt-6.3-astra':
        prefs['fast'] = 'xingchi/gpt-6.1-sol#low'
    return prefs


def validated(key, value):
    if key not in DEFAULTS or type(value) is not type(DEFAULTS[key]):
        raise ValueError('Unknown setting or invalid value.')
    if key in OPTIONS and value not in OPTIONS[key]:
        raise ValueError('Choose one of the listed options.')
    if key in LIMITS and not LIMITS[key][0] <= value <= LIMITS[key][1]:
        raise ValueError('Value outside the allowed range.')
    if isinstance(value, str):
        value = value.strip()
        if len(value) > (2000 if key == 'instructions' else 180):
            raise ValueError('That setting is too long.')
        if key == 'accent' and not re.fullmatch('#[0-9a-fA-F]{6}', value):
            raise ValueError('Choose a valid accent color.')
        if key == 'project' and (not value or len(value) > 64):
            raise ValueError('Use a project name between 1 and 64 characters.')
        if key in ('model', 'fast', 'imageModel', 'videoModel') and value and not re.fullmatch(r'[^\s/#]+/[^\s#]+(?:#[\w.-]+)?', value):
            raise ValueError('Use a provider/model ID, optionally followed by #variant.')
    return value


def load():
    prefs = defaults()
    try:
        values = json.loads((CONFIG / 'preferences.json').read_text())
    except (OSError, ValueError):
        return prefs
    if isinstance(values, dict):
        for key, value in values.items():
            try:
                prefs[key] = validated(key, value)
            except ValueError:
                continue
    return prefs


def save(prefs):
    CONFIG.mkdir(parents=True, mode=0o700, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=CONFIG, mode='w', delete=False) as f:
        json.dump(prefs, f, ensure_ascii=False, indent=2)
    os.replace(f.name, CONFIG / 'preferences.json')


def skill_files():
    result = {}
    for root in (Path.home()/'.agents/skills', CONFIG.parent/'opencode/skills'):
        for path in sorted(root.glob('*/SKILL.md')):
            if path.is_file():
                result[path.parent.name.casefold()] = path
    return result


def route(prefs, text):
    complex_task = re.search(r'\b(code|debug|implement|build|research|plan|compare|analy[sz]e|explain|project|create|write|edit|then|script|design|develop)\b', text, re.I)
    if prefs['routing'] and prefs['fast'] and len(text) <= 140 and not complex_task and not text.startswith('@'):
        return prefs['fast']
    return prefs['model']
