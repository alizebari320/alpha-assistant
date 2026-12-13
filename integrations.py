"""Explicit app requests, drafts and generated media. External actions retain review."""

import datetime
from pathlib import Path
import re
import shutil
from urllib.parse import quote, urlencode, urlparse

import desktop

SITES = {
    'github': ('github', 'github.com'), 'git hub': ('github','github.com'),
    'gmail': ('google','mail.google.com'), 'calendar': ('google','calendar.google.com'),
    'google calendar': ('google','calendar.google.com'), 'whatsapp': ('social','web.whatsapp.com'),
    'telegram': ('social','web.telegram.org'), 'instagram': ('instagram','www.instagram.com'),
}


def check_site(url, prefs):
    host = urlparse(url).hostname or ''
    for group, domain in SITES.values():
        domain = domain.removeprefix('www.').removeprefix('web.')
        if (host == domain or host.endswith('.' + domain)) and not prefs[group]:
            raise ValueError('Enable this connection in Integrations first.')


def parse(text):
    q = text.strip().rstrip('.!?')
    match = re.fullmatch(r'(?:search|find on) (github|gmail|instagram|google calendar) (?:for )?(.+)',q,re.I)
    if match:
        site, term = match[1].lower(), quote(match[2],safe='')
        return ('url', SITES[site][0], {'github':'https://github.com/search?q=',
            'gmail':'https://mail.google.com/mail/u/0/#search/', 'instagram':'https://www.instagram.com/explore/search/keyword/?q=',
            'google calendar':'https://calendar.google.com/calendar/u/0/r/search?q='}[site]+term)
    if match := re.fullmatch(r'(?:open|launch|start) (?:my |the )?(.+)',q,re.I):
        if match[1].lower() in SITES:
            group, host = SITES[match[1].lower()]
            return 'url', group, 'https://'+host+'/'
    if match := re.fullmatch(r'(?:create|draft|compose) (?:a |an )?(gmail|email|calendar event|whatsapp|telegram)(?: message)?[ :]+(.+)',text,re.I|re.S):
        kind, body = match[1].lower(), match[2]
        if kind in ('gmail','email'):
            return 'url','google','https://mail.google.com/mail/?'+urlencode({'view':'cm','body':body})
        if kind == 'calendar event':
            return 'url','google','https://calendar.google.com/calendar/render?'+urlencode({'action':'TEMPLATE','text':body})
        url = 'https://web.whatsapp.com/send?text=' if kind == 'whatsapp' else 'https://t.me/share/url?url=&text='
        return 'url','social',url+quote(body,safe='')
    if match := re.fullmatch(r'(?:generate|make|create) (?:a |an )?(image|video)(?: of| showing)?[ :]+(.+)',text,re.I|re.S):
        return match[1].lower(), 'media', match[2]
    if match := re.fullmatch(r'(?:show |check )?git (status|log|diff)(?: in (.+))?',q,re.I):
        return 'git', 'github', (match[1].lower(), match[2] or '.')
    if match := re.fullmatch(r'(?:open|read|summarize) (.+\.(?:pdf|xlsx?|docx?|pptx?|od[pts]))',q,re.I):
        return ('open' if q.lower().startswith('open ') else 'read'),'office',match[1]


def run(request, prefs, approve, api):
    kind, group, value = request
    if not prefs[group]:
        raise ValueError('Enable this connection in Integrations first.')
    if kind == 'url':
        return desktop.perform({'action':'url','value':value,'browser':prefs['browser']}, approve)
    if kind == 'git':
        cmd, folder = value
        path = desktop.local_path(folder,approve)
        if not (path/'.git').exists():
            raise ValueError('Specify a Git project, for example “git status in alpha-assistant”.')
        args = {'status':['status','--short','--branch'],'diff':['diff','--stat'],'log':['log','-8','--oneline']}[cmd]
        return 'Git '+cmd+'\n'+desktop.checked(['git','-C',str(path),*args])[:8000]
    if kind in ('open','read'):
        path = desktop.local_path(value,approve)
        if not path.is_file():
            raise ValueError('Give the full path to an existing document.')
        if kind == 'read':
            return desktop.document_text(path)
        approve('Open this document?',str(path))
        desktop.Gio.AppInfo.launch_default_for_uri(path.as_uri(),None)
        return f'Opened {path.name}.'
    output = Path.home()/'Downloads'/datetime.datetime.now().strftime('ALPHA-%Y%m%d-%H%M%S-%f')
    model = prefs[kind+'Model']
    if not model and (kind != 'image' or not shutil.which('create-image')):
        raise ValueError(f'Choose a {kind} model in Integrations first.')
    approve('Generate a '+kind+'?',f'{model or "create-image · Pollinations"}\n\n{value}\n\nSave to {output.parent}')
    output.parent.mkdir(exist_ok=True)
    if not model:
        import subprocess
        path = str(output)+'.png'
        subprocess.run(['create-image',value,'feed',path],check=True,timeout=200,capture_output=True)
    else:
        path = api('media',{'model':model, 'media':kind, 'prompt':value, 'destination':str(output)})['file']
    return f'Saved the {kind} in Downloads.\n{path}'
