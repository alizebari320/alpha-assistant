"""ALPHA's floating controller. GTK owns UI state and worker event dispatch."""

import json
import signal
import subprocess
import sys
import threading

import gi
gi.require_version('WebKit2', '4.1')
from widgets import Gdk, Gtk, HERE, ICON, button, column, icon, label, logo, scroll, theme
from gi.repository import GLib, WebKit2

from history import DATA, History
import preferences
import screen
from tasks import Queue, spawn, stop, write


class Assistant:
    def __init__(self, server, muted=False):
        self.server = server
        self.prefs = preferences.load()
        self.history = History()
        self.history.switch(self.prefs['project'])
        self.queue = Queue(self)
        self.focus = self.speech = self.app = self.reader = None
        self.muted = muted or self.prefs['startMuted']
        self.voice_muted = self.prefs['silent']
        self.finishing = self.capturing = self.dictate = self.closed = False
        self.ready = self.orb_ready = self.position_pending = False
        self.token = 0
        self.voice_mode = 'pause'
        self.partial = self.visible = ''
        self.state, self.phase = 'Starting', 'loading'
        self.drag_start = self.custom_position = None
        self.build()

    def build(self):
        GLib.set_application_name('ALPHA ASSISTANT')
        Gtk.Window.set_default_icon_from_file(ICON)
        self.css = Gtk.CssProvider()
        theme(self.css, self.prefs)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), self.css,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        win = self.win = Gtk.Window(title='ALPHA ASSISTANT')
        win.set_name('alpha')
        win.set_decorated(False)
        win.set_keep_above(True)
        win.set_resizable(False)
        win.set_accept_focus(False)
        win.set_focus_on_map(False)
        win.set_skip_taskbar_hint(True)
        win.set_skip_pager_hint(True)
        win.set_app_paintable(True)
        visual = win.get_screen().get_rgba_visual()
        if visual:
            win.set_visual(visual)
        win.connect('delete-event', self.close)
        win.connect('size-allocate', self.reposition)
        win.connect('map-event', self.reposition)
        card = column('card')
        win.add(card)
        bar = Gtk.Box(spacing=6)
        bar.set_name('bar')
        card.add(bar)
        handle = Gtk.EventBox(visible_window=False, above_child=True)
        handle.connect('button-press-event', self.press)
        handle.connect('button-release-event', self.release)
        handle.connect('motion-notify-event', self.drag)
        handle.add_events(Gdk.EventMask.BUTTON1_MOTION_MASK)
        handle.set_tooltip_text('Open ALPHA  ·  Drag to move')
        bar.pack_start(handle, True, True, 0)
        heading = Gtk.Box(spacing=4)
        handle.add(heading)
        self.badge = Gtk.Overlay()
        heading.add(self.badge)
        self.orb = WebKit2.WebView.new_with_context(WebKit2.WebContext.new_ephemeral())
        self.orb.set_background_color(Gdk.RGBA(0, 0, 0, 0))
        self.orb.set_size_request(68, 68)
        self.orb.set_valign(Gtk.Align.CENTER)
        self.orb.set_can_focus(False)
        self.orb.connect('load-changed', self.on_load)
        self.orb.connect('context-menu', lambda *_: True)
        self.load_orb()
        self.badge.add(self.orb)
        self.set_logo()
        self.title = column(gap=2, valign=Gtk.Align.CENTER)
        self.title.set_size_request(112, -1)
        self.title.add(label('ALPHA', 'brand'))
        self.status = label('Starting', 'status', 16, 1)
        self.title.add(self.status)
        heading.pack_start(self.title, True, True, 0)
        self.mic = button('microphone-sensitivity-high', 'Mute microphone', self.mute)
        self.speaker = button('audio-volume-high', 'Mute voice', self.mute_voice)
        self.parts = {'showLogo': self.badge, 'showStatus': self.title}
        self.keys = []
        for part, control, key in [('showMic', self.mic, 'Z'), ('showSpeaker', self.speaker, 'X')]:
            group = column('sound', 2, valign=Gtk.Align.CENTER)
            keycap = label('Alt+' + key, 'keycap')
            keycap.set_xalign(.5)
            self.keys.append(keycap)
            group.add(control)
            group.add(keycap)
            bar.add(group)
            self.parts[part] = group
        for part, glyph, hint, callback in [
            ('showStop', 'media-playback-stop', 'Cancel · Alt+Q', self.cancel),
            ('showHistory', 'document-open-recent', 'History · Alt+H', self.show_history),
            ('showTasks', 'view-list', 'Tasks · Alt+T', lambda: self.open('tasks')),
            ('showSettings', 'emblem-system', 'Settings', lambda: self.open('settings')),
            ('showClose', 'window-close', 'End session · Alt+A', self.close)]:
            self.parts[part] = button(glyph, hint, callback)
            bar.add(self.parts[part])
        self.options = label('', 'metadata', 43, 2)
        card.add(self.options)
        self.prompt = column('prompt', 4)
        self.prompt.add(label('YOU', 'eyebrow'))
        self.caption = label('', 'caption', 42, 3)
        self.prompt.add(self.caption)
        card.add(self.prompt)
        self.progress = label('', 'progress', 42, 2)
        card.add(self.progress)
        self.reply = column('reply', 5)
        self.reply_heading = label('ALPHA', 'eyebrow')
        self.reply.add(self.reply_heading)
        self.output = label('', 'output', 42)
        self.output.set_selectable(True)
        self.scroller = scroll(self.output, 235)
        self.scroller.set_size_request(350, -1)
        self.output.connect('size-allocate', self.fit_reply)
        self.reply.add(self.scroller)
        card.add(self.reply)
        self.review = Gtk.Box(spacing=8)
        self.review.set_name('review')
        for text, ok in [('Cancel', False), ('Allow once', True)]:
            control = Gtk.Button(label=text)
            if ok:
                control.set_name('allow')
            control.connect('clicked', lambda _, value=ok: self.decide(value))
            self.review.pack_start(control, True, True, 0)
        card.add(self.review)
        card.show_all()
        self.update_controls()
        self.refresh()
        win.show()

    def load_orb(self):
        self.orb_ready = False
        code = (HERE / 'waveOrb.js').read_text()
        still = json.dumps(self.prefs['motion'] == 'Still')
        self.orb.load_html('''<!doctype html><meta charset="utf-8">
            <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
            <style>body {margin:0; overflow:hidden} canvas {display:block; width:100vw; height:100vh}</style>
            <canvas></canvas><script>''' + code + '''
            window.wave=createWaveOrb(document.querySelector('canvas'),{state:'loading',radius:0.8,still:''' + still + '});</script>', None)

    def set_logo(self):
        if hasattr(self, 'mark'):
            self.mark.destroy()
        self.mark = logo(40, self.prefs['logo'])
        self.mark.set_halign(Gtk.Align.CENTER)
        self.mark.set_valign(Gtk.Align.CENTER)
        self.badge.add_overlay(self.mark)
        self.mark.show()

    def reposition(self, *_):
        if not self.position_pending:
            self.position_pending = True
            GLib.idle_add(self.place)

    def place(self):
        self.position_pending = False
        if self.closed or not self.win.get_window():
            return
        display = self.win.get_display()
        monitor = display.get_primary_monitor() or display.get_monitor(0)
        area = monitor.get_workarea()
        width, height = self.win.get_size()
        pos = self.prefs['position']
        x = area.x + (area.width - width) // 2
        y = area.y + 8
        if pos == 'Center':
            y = area.y + (area.height - height) // 2
        elif pos.startswith('Bottom'):
            y = area.y + area.height - height - 16
            if pos.endswith('right'):
                x = area.x + area.width - width - 16
        if self.custom_position:
            x, y = self.custom_position
        self.win.move(max(area.x, min(x, area.x + area.width - width)),
                      max(area.y, min(y, area.y + area.height - height)))

    def press(self, _, event):
        if event.button == 1:
            self.drag_start = (event.x_root, event.y_root, *self.win.get_position())

    def drag(self, _, event):
        if self.drag_start and event.state & Gdk.ModifierType.BUTTON1_MASK:
            x, y, left, top = self.drag_start
            if abs(event.x_root - x) + abs(event.y_root - y) > 5:
                self.custom_position = (int(left + event.x_root - x), int(top + event.y_root - y))
                self.place()

    def release(self, _, event):
        if self.drag_start and event.button == 1:
            x, y = self.drag_start[:2]
            self.drag_start = None
            if abs(event.x_root - x) + abs(event.y_root - y) <= 5:
                if self.app and self.app.win.get_visible():
                    self.app.win.hide()
                else:
                    self.open('chat')

    def on_load(self, _view, event):
        if event == WebKit2.LoadEvent.FINISHED:
            self.orb_ready = True
            self.animate('setState', self.phase)

    def animate(self, method, arg):
        if self.orb_ready and not self.closed:
            script = 'window.wave?.' + method + '(' + json.dumps(arg) + ')'
            self.orb.evaluate_javascript(script, -1, None, None, None, None, None)

    def update_controls(self):
        for control, muted, glyph, name, key in (
            (self.mic, self.muted, 'microphone-sensitivity', 'microphone', 'Z'),
            (self.speaker, self.voice_muted, 'audio-volume', 'ALPHA’s voice', 'X'),
        ):
            icon(control, glyph + ('-muted' if muted else '-high'))
            tip = ('Unmute' if muted else 'Mute') + f' {name} · Alt+{key}'
            control.set_tooltip_text(tip)
            control.get_accessible().set_name(tip)
            control.set_name('muted' if muted else 'audio-on')
        for key, part in self.parts.items():
            part.set_visible(self.prefs[key])
        if not self.prefs['showLogo'] and not self.prefs['showStatus']:
            self.title.show()
            self.status.hide()
        else:
            self.status.show()
        for key in self.keys:
            key.set_visible(self.prefs['showKeys'])
        self.orb.set_opacity(.42 if self.prefs['motion'] == 'Quiet' else 1)
        info = []
        if self.prefs['showVoice']:
            info.append(self.prefs['voice'])
        if self.prefs['showModel']:
            info.append(self.prefs['model'] or preferences.configured_model() or 'OpenCode default')
        self.options.set_text('   /   '.join(info))
        self.options.set_visible(bool(info))

    def show(self, state, phase):
        self.state, self.phase = state, phase
        silent = phase == 'speaking' and self.voice_muted
        self.status.set_text('Voice muted' if silent else state)
        self.mark.set_opacity(.65 if phase == 'off' or silent else 1)
        self.animate('setState', 'idle' if silent else phase)
        self.animate('setBands', {})

    def fit_reply(self, widget, _allocation):
        height = min(235, widget.get_layout().get_pixel_size().height + 5)
        if self.scroller.get_min_content_height() != height:
            self.scroller.set_min_content_height(height)

    def display(self, text, feedback=None):
        style = self.output.get_style_context()
        if self.output.get_text() != text:
            for name in ('result', 'error'):
                style.remove_class(name)
            if feedback:
                style.add_class(feedback)
            self.output.set_text(text)
            self.scroller.get_vadjustment().set_value(0)
        self.reply.set_visible(bool(text) and (self.prefs['showReply'] or bool(self.queue.reviews) or feedback == 'error'))

    def refresh(self):
        review = self.queue.reviews[0] if self.queue.reviews else None
        task = review or self.focus
        question = task.question if task else ''
        answer = task.result if task else ''
        feedback = 'error' if task and task.state == 'Failed' else 'result'
        progress = task.state if task and not task.done and not review else ''
        if review:
            answer = review.review['title'] + '\n\n' + review.review['detail']
            feedback = None
        elif self.partial:
            question, answer, progress = self.partial, '', ''
        if self.app and self.app.win.get_visible() and not review:
            question = answer = progress = ''
        self.review.set_visible(bool(review))
        self.caption.set_text(question)
        self.prompt.set_visible(bool(question) and (self.prefs['showPrompt'] or bool(review)))
        self.reply_heading.set_text('REVIEW   /   ' + review.settings['project'] if review else 'ALPHA')
        self.progress.set_text(progress)
        self.progress.set_visible(bool(progress) and self.prefs['showProgress'])
        self.display(answer, feedback)
        if review:
            self.show('Review', 'acting')
        elif self.voice_mode == 'speak':
            self.show('Speaking', 'speaking')
        elif self.finishing:
            self.show('Transcribing', 'thinking')
        elif self.dictate:
            self.show('Dictating', 'listening')
        elif self.capturing:
            self.show('Listening', 'listening')
        elif self.queue.active:
            self.show('Working' if len(self.queue.active) == 1 else f'{len(self.queue.active)} tasks', 'thinking')
        elif self.muted:
            self.show('Muted', 'off')
        elif self.ready:
            self.show('Listening', 'listening')
        if self.app:
            self.app.status()

    def audio(self, cmd, text=''):
        self.token += 1
        self.voice_mode = cmd
        if self.speech:
            options = {k: self.prefs[k] for k in ('language', 'voice', 'speed', 'pause', 'live')}
            write(self.speech, {'token': self.token, 'cmd': cmd, 'text': text, 'options': options,
                                'monitor': not self.muted and self.prefs['interrupt'] == 'Say Alpha'})

    def listen(self):
        if self.closed or self.finishing:
            return
        if self.ready:
            self.audio('pause' if self.muted else 'listen')
        self.refresh()

    def mute(self):
        self.muted = not self.muted
        self.update_controls()
        if not self.speech:
            self.start_speech()
        if self.voice_mode == 'speak' and self.voice_muted and not self.muted:
            self.listen()
        elif self.voice_mode == 'speak':
            write(self.speech, {'cmd':'monitor', 'enabled':not self.muted and self.prefs['interrupt'] == 'Say Alpha'})
        elif self.ready and self.muted and self.voice_mode == 'listen':
            self.finishing = True
            write(self.speech, {'cmd': 'finish', 'token': self.token})
        elif not self.finishing:
            self.listen()
        self.refresh()

    def mute_voice(self):
        self.voice_muted = not self.voice_muted
        self.update_controls()
        if self.voice_mode == 'speak':
            write(self.speech, {'cmd': 'voice', 'muted': self.voice_muted})
        self.refresh()

    def cancel(self):
        if self.queue.reviews:
            self.queue.cancel(self.queue.reviews[0])
        elif self.capturing or self.dictate or self.voice_mode == 'speak' or self.finishing:
            self.partial = ''
            self.capturing = self.finishing = self.dictate = False
            self.listen()
        elif self.queue.active:
            self.queue.cancel(self.queue.active[-1])
        else:
            self.focus = None
            self.refresh()

    def ask(self, text, dictate=False):
        if text.strip() and not self.closed:
            if self.voice_mode == 'speak':
                self.listen()
            self.focus = self.queue.submit(text.strip(), dictate)
            self.changed(self.focus)

    def decide(self, ok):
        if self.queue.reviews:
            self.queue.decide(self.queue.reviews[0], ok)

    def changed(self, task):
        if task.done and task is self.focus and task.spoken and task.state == 'Completed' and self.ready:
            if not (self.voice_muted or self.finishing or self.capturing or self.dictate or self.queue.reviews):
                self.audio('speak', task.spoken)
        self.refresh()
        if self.app:
            self.app.changed(task)

    def audio_event(self, proc, data):
        if self.closed or proc is not self.speech:
            return
        event = data['event']
        if event == 'ready':
            self.ready = True
            self.listen()
        elif event == 'exit':
            self.speech = None
            self.ready = False
            self.audio_error('Check speech setup. Press Alt+Z to retry.')
        elif data.get('token') != self.token:
            return
        elif event == 'text':
            accept = self.finishing or not self.muted
            dictate = self.dictate
            self.partial = ''
            self.finishing = self.capturing = self.dictate = False
            self.listen()
            if accept:
                self.ask(data['text'], dictate)
        elif event == 'level':
            if self.prefs['motion'] == 'Glow':
                self.animate('setBands', dict.fromkeys(['low', 'mid', 'high', 'all'], data['value']))
        elif event == 'partial':
            self.partial = data['text']
            self.refresh()
        elif event in ('capturing', 'decoding', 'interrupted', 'listening'):
            self.capturing = event not in ('listening', 'interrupted')
            if event == 'interrupted':
                self.voice_mode = 'listen'
            self.refresh()
            if event == 'decoding' and not self.queue.reviews:
                self.show('Transcribing', 'thinking')
        elif event == 'spoken':
            self.listen()
            if not data['ok']:
                self.notice(data.get('text', 'Audio playback failed. Check Sound settings.'))
        elif event == 'error':
            self.audio_error(data['text'])

    def notice(self, text):
        if self.app:
            self.app.notice(text)
        if not self.queue.reviews:
            self.display((self.output.get_text() + '\n' + text).strip(), 'error')

    def audio_error(self, text):
        self.finishing = self.capturing = self.dictate = False
        self.partial = ''
        self.muted = True
        self.voice_mode = 'pause'
        self.update_controls()
        self.show('Audio offline', 'error')
        self.notice(text)

    def marker(self, task, data):
        if self.prefs['desktop'] and screen.target_for(task.question):
            try:
                screen.draw_marker(data['box'], data['mode'], self.prefs['accent'], data['dimensions'])
            except (ValueError, ImportError) as error:
                self.notice(str(error))

    def capture(self):
        if self.closed:
            return False
        if self.prefs['desktop'] and self.prefs['screen'] == 'Live window' and not self.reader:
            self.reader = subprocess.Popen([sys.executable, str(HERE / 'screen.py')], text=True,
                                            stdout=subprocess.PIPE, start_new_session=True)
            def read(proc):
                try:
                    labels = json.loads(proc.communicate(timeout=4)[0])
                except (subprocess.TimeoutExpired, ValueError):
                    stop(proc)
                    proc.wait()
                    labels = ''
                GLib.idle_add(self.context, proc, labels)
            threading.Thread(target=read, args=(self.reader,), daemon=True).start()
        return True

    def context(self, proc, labels):
        if self.reader is proc:
            self.visible = labels
            self.reader = None

    def set_pref(self, key, value):
        value = preferences.validated(key, value)
        prefs = self.prefs | {key: value}
        preferences.save(prefs)
        self.prefs = prefs
        if key in ('theme', 'accent', 'font', 'motion'):
            theme(self.css, prefs)
        if key == 'logo':
            self.set_logo()
        if key == 'motion':
            self.load_orb()
        if key == 'position':
            self.custom_position = None
            self.place()
        if key == 'project':
            self.history.switch(value)
            self.focus = None
        if key in ('screen', 'desktop'):
            stop(self.reader)
            self.reader = None
            self.visible = ''
            self.capture()
        if key == 'parallel':
            self.queue.pump()
        if key in ('language', 'pause', 'live') and self.voice_mode == 'listen' and not self.capturing:
            self.listen()
        if key == 'interrupt' and self.voice_mode == 'speak':
            write(self.speech, {'cmd':'monitor', 'enabled':not self.muted and value == 'Say Alpha'})
        self.update_controls()
        self.refresh()

    def show_history(self):
        self.open('history')

    def open(self, page):
        from workspace import Workspace
        if not self.app:
            self.app = Workspace(self)
        self.app.open(page)
        self.win.set_keep_above(True)
        self.refresh()

    def dispatch(self, command):
        if command in ('chat', 'history', 'tasks', 'memory', 'settings'):
            self.open(command)
        elif command == 'screen':
            self.ask('Analyze my screen')
        elif command == 'dictate':
            self.dictate = not self.dictate
            self.muted = False
            self.capturing = self.finishing = False
            self.partial = ''
            self.update_controls()
            if not self.speech:
                self.start_speech()
            self.listen()
        elif command == 'mute':
            self.mute()
        elif command == 'mute-voice':
            self.mute_voice()
        elif command == 'cancel':
            self.cancel()

    def control(self, *_):
        with self.server.accept()[0] as client:
            client.settimeout(.3)
            try:
                command = client.recv(32).decode()
                if command in ('stop', 'toggle'):
                    client.sendall(b'Off')
                    self.close()
                    return False
                self.dispatch(command)
                status = 'Muted' if self.muted else self.state
                if self.voice_muted:
                    status += ' · Voice muted'
                client.sendall(status.encode())
            except (OSError, UnicodeError):
                pass
        return True

    def close(self, *_):
        if not self.closed:
            self.closed = True
            self.queue.close()
            stop(self.reader)
            stop(self.speech)
            if self.app:
                self.app.win.destroy()
            self.win.destroy()
            self.history.db.close()
            if Gtk.main_level():
                Gtk.main_quit()
        return False

    def start_speech(self):
        try:
            self.speech = spawn([DATA / 'venv/bin/python', HERE / 'speech.py'], self.audio_event)
        except FileNotFoundError:
            self.audio_error('Run the installer to set up local speech.')

    def run(self, command='start'):
        GLib.io_add_watch(self.server.fileno(), GLib.PRIORITY_DEFAULT, GLib.IO_IN, self.control)
        for sig in [signal.SIGTERM, signal.SIGINT]:
            GLib.unix_signal_add(GLib.PRIORITY_HIGH, sig, self.close)
        self.start_speech()
        self.dispatch(command)
        self.capture()
        GLib.timeout_add_seconds(2, self.capture)
        Gtk.main()
