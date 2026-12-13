"""English port of OpenLive's voiceText.ts isJunk and endsMidThought (Apache-2.0).

Adapted for Python and one English transcription model. Also reject bracketed sounds.
"""

import re

HALLUCINATIONS = {
    'you', 'thank you', 'thanks for watching', 'thank you for watching',
    'please subscribe', 'subtitles by the amaraorg community', 'music', 'silence',
}
TRAILING = set('to the a an and but so or of for with my your is are that on at in '
               'because if when then like about into um uh'.split())


def junk(text):
    words = re.sub(r'[^\w\s]', '', text.casefold()).strip()
    return (len(words) < 2 or words in HALLUCINATIONS or
            bool(re.fullmatch(r'\[.*?\]|\(.*?\)', text.strip())))


def unfinished(text):
    words = re.sub(r'[^a-z0-9\s]', '', text.lower()).split()
    return bool(words and not text.rstrip().endswith('?') and words[-1] in TRAILING)


def interrupted(text):
    match = re.match(r'^[\W_]*(?:(?:hey|hi)\s+)?(?:alpha|alfa|ألفا|الفا|ئەلفا)\b[\W_]*', text, re.I)
    return text[match.end():] if match else None
