"""Preferences pages. Discrete controls apply immediately, free text uses explicit save."""

import subprocess
import threading
from pathlib import Path

from gi.repository import GLib
from widgets import Gtk, action, column, label, scroll
from history import DATA
from shortcuts import COMMANDS
import preferences


class Settings:
    def __init__(self, app):
        self.app = app
        self.owner = app.owner
        self.loading = False

    def apply(self, key, value, reload=False):
        try:
            self.owner.set_pref(key, value)
        except (ValueError, OSError) as error:
            self.app.notice(str(error))
            return
        self.app.notice('')
        if key == 'logo':
            self.app.brand()
        if reload:
            GLib.idle_add(self.app.open, self.app.page)

    def field(self, into, key, title, hint='', reload=False):
        value = self.owner.prefs[key]
        box = Gtk.Box(spacing=12)
        box.set_name('setting')
        desc = column(gap=4, valign=Gtk.Align.CENTER)
        desc.add(label(title, 'field', 39))
        if hint:
            desc.add(label(hint, 'hint', 48))
        box.pack_start(desc, True, True, 0)
        if isinstance(value, bool):
            control = Gtk.Switch(active=value)
            control.connect('notify::active', lambda widget, _: self.apply(key, widget.get_active(), reload))
        elif key in preferences.OPTIONS:
            control = Gtk.ComboBoxText()
            for option in preferences.OPTIONS[key]:
                control.append(option, option)
            control.set_active_id(value)
            control.connect('changed', lambda widget: self.apply(key, widget.get_active_id(), reload))
        elif key in preferences.LIMITS:
            low, high = preferences.LIMITS[key]
            control = Gtk.SpinButton.new_with_range(low, high, 10 if key == 'pause' else 1)
            control.set_value(value)
            control.connect('value-changed', lambda widget: self.apply(key, widget.get_value_as_int()))
        else:
            control = Gtk.Entry(text=value, placeholder_text='provider/model#variant', width_chars=28)
            control.connect('activate', lambda widget: self.apply(key, widget.get_text()))
            catalog = self.app.catalog.get({'imageModel':'image', 'videoModel':'video'}.get(key,'chat'), [])
            if catalog:
                store = Gtk.ListStore(str)
                for model in catalog:
                    store.append([model])
                completion = Gtk.EntryCompletion(model=store, text_column=0, minimum_key_length=1)
                completion.set_match_func(lambda comp, query, it: query in comp.get_model()[it][0].casefold())
                control.set_completion(completion)
        control.set_valign(Gtk.Align.CENTER)
        control.get_accessible().set_name(title)
        box.add(control)
        if isinstance(control, Gtk.Entry) and key not in preferences.LIMITS:
            box.add(action('Save', lambda: self.apply(key, control.get_text())))
        into.add(box)

    def section(self, title, *fields):
        self.rows.add(label(title.upper(), 'group'))
        for field in fields:
            self.field(self.rows, *field)

    def page(self, page, rows):
        self.rows = rows
        getattr(self, page)()

    def settings(self):
        self.section('How ALPHA responds', ('persona', 'Personality'))
        self.rows.add(label('Custom instructions', 'field'))
        editor = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False)
        editor.get_buffer().set_text(self.owner.prefs['instructions'])
        editor.get_accessible().set_name('Custom instructions')
        entry = scroll(editor, 160)
        entry.set_min_content_height(78)
        self.rows.add(entry)
        def save():
            buf = editor.get_buffer()
            self.apply('instructions', buf.get_text(*buf.get_bounds(), True))
        self.rows.add(action('Save instructions', save))
        self.section('Model routing', ('local', 'Handle common commands locally'),
                     ('routing', 'Use a faster model for simple questions'))
        self.models()
        self.field(self.rows, 'model', 'Main model', 'Default · ' + (preferences.configured_model() or 'OpenCode'))
        self.field(self.rows, 'fast', 'Fast model', 'Leave blank to use the main model.')
        self.section('Computer control', ('parallel', 'Simultaneous tasks'),
                     ('desktop', 'Allow desktop actions', 'Review commands, app installs, typing, clicks and file changes before they run.'),
                     ('screen', 'Screen context', 'Live window includes visible accessibility labels in model requests while ALPHA is running.'),
                     ('marker', 'When I ask to point', 'Try “Point to Save” or “Ping Downloads”.'))
        self.section('Keyboard shortcuts')
        for name, keys in COMMANDS.values():
            line = Gtk.Box(spacing=12)
            line.pack_start(label(name.split('· ')[-1], 'field'), True, True, 0)
            line.add(label(keys.replace('<','').replace('>','+').title(), 'timestamp'))
            self.rows.add(line)

    def models(self):
        if self.app.catalog:
            self.rows.add(label('Type part of a model ID to search OpenCode. Press Enter or Save to apply it.', 'hint', 60))
        else:
            self.rows.add(action('Load OpenCode model suggestions', self.fetch))

    def fetch(self):
        if self.loading:
            return
        self.loading = True
        self.app.notice('Loading model list…')
        def run():
            from engine import api
            try:
                catalog = api('catalog', {'catalog': True})
            except (ValueError, OSError, subprocess.SubprocessError):
                catalog = {}
            GLib.idle_add(self.loaded, catalog)
        threading.Thread(target=run, daemon=True).start()

    def loaded(self, catalog):
        self.loading = False
        self.app.catalog = catalog
        if not catalog:
            self.app.notice('Could not load the model list. Check your OpenCode connection.')
        elif self.app.page in ('settings','integrations') and self.app.win.get_visible():
            self.app.open(self.app.page)

    def voice(self):
        self.section('Speech', ('language', 'Language', 'Automatic uses Whisper. Choose a Kurdish language explicitly.'),
                     ('voice', 'Piper voice', 'LJ and Amy · female. Ryan and Alan · male. Arabic uses Kareem. Kurdish uses its local voice.'),
                     ('speed', 'Speaking speed (%)'), ('interrupt', 'Interrupt a reply'),
                     ('live', 'Show live transcription'), ('pause', 'Pause before sending (ms)'),
                     ('startMuted', 'Start with the microphone muted'), ('silent', 'Start with spoken replies muted'))
        self.section('Local speech packs')
        for name, code in preferences.LANGUAGES.items():
            if code not in ('ckb', 'kmr'):
                continue
            root = DATA / 'languages' / code
            ready = all(p.exists() for p in (DATA / 'kurdish-venv/bin/python', root / 'recognizer/model.safetensors', root / 'voice/model.onnx'))
            self.rows.add(label(name + ('   ·   Installed' if ready else '   ·   Run ./install-languages.sh ' + code), 'hint'))
        for name, path in preferences.VOICES.items():
            if name != 'LJ' and not (DATA / 'voices' / Path(path).name).exists():
                self.rows.add(label('To install ' + name + ', run ./install-voices.sh ' + name, 'hint'))

    def appearance(self):
        self.section('Floating panel', ('position', 'Position'), ('logo', 'Alpha 7 finish'), ('motion', 'Wave animation'),
                     ('theme', 'Surface'), ('font', 'Text size (px)'))
        colors = Gtk.Box(spacing=10)
        colors.pack_start(label('Accent', 'field'), True, True, 0)
        for name, value in [('Orange', '#ff8c00'), ('Amber', '#ffb347'), ('Ice', '#70d4ff'), ('Mint', '#6be3ba')]:
            colors.add(action(name, lambda v=value: self.apply('accent', v)))
        self.rows.add(colors)
        self.section('Visible on the panel', ('showLogo','Alpha 7 logo'), ('showStatus','Status'),
                     ('showMic','Microphone'), ('showSpeaker','Speaker'), ('showKeys','Shortcut hints'),
                     ('showPrompt','Your prompt'), ('showReply','ALPHA’s reply'), ('showProgress','Short task updates'),
                     ('showStop','Stop'), ('showHistory','History'), ('showTasks','Tasks'), ('showSettings','Settings'),
                     ('showVoice','Voice name'), ('showModel','Model name'), ('showClose','Quit button'))

    def integrations(self):
        self.section('Apps and documents', ('browser', 'Open links with'),
                     ('github', 'GitHub and Git', 'Search GitHub or ask for git status, log or diff in a project.'),
                     ('google', 'Gmail and Google Calendar', 'Search mail, draft an email or create a calendar event draft.'),
                     ('social', 'WhatsApp and Telegram', 'Open the web app or prepare a draft for review.'),
                     ('instagram', 'Instagram', 'Open Instagram or search by keyword.'),
                     ('office', 'PDF, Word, Excel and PowerPoint', 'Read and create documents with LibreOffice and Poppler.'))
        self.section('Content creation', ('media','Image and video generation', 'Review the prompt and destination before each request.'))
        self.models()
        self.field(self.rows, 'imageModel', 'Image model', 'Leave blank to use create-image if installed.')
        self.field(self.rows, 'videoModel', 'Video model', 'Select a model before generating a video.')
