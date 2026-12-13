"""Small GNOME window hosting OpenLive's orb and the two local workers."""

import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading

import gi
gi.require_version('Gdk', '3.0')
gi.require_version('GdkPixbuf', '2.0')
gi.require_version('Gtk', '3.0')
gi.require_version('WebKit2', '4.1')
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango, WebKit2

from history import DATA, History

HERE = Path(__file__).resolve().parent
ICON = str(HERE / 'assets' / 'alpha7-icon.png')


def logo(size):
    # Keep the edges sharp on HiDPI displays, independently of the WebGL canvas.
    pixels = GdkPixbuf.Pixbuf.new_from_file_at_scale(ICON, size * 2, size * 2, True)
    image = Gtk.Image.new_from_surface(Gdk.cairo_surface_create_from_pixbuf(pixels, 2, None))
    image.get_accessible().set_name('Alpha 7 Esports')
    return image


def label(text, name):
    widget = Gtk.Label(label=text, xalign=0)
    widget.set_name(name)
    widget.set_line_wrap(True)
    widget.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
    return widget


def icon(button, name):
    button.set_image(Gtk.Image.new_from_icon_name(name + '-symbolic', Gtk.IconSize.BUTTON))


def button(name, hint, call):
    widget = Gtk.Button()
    icon(widget, name)
    widget.get_accessible().set_name(hint)
    widget.set_tooltip_text(hint)
    widget.connect('clicked', lambda _: call())
    return widget


def stop(proc):
    if proc and proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass


def write(proc, payload):
    try:
        print(json.dumps(payload) if isinstance(payload, dict) else payload,
              file=proc.stdin, flush=True)
    except (BrokenPipeError, ValueError):
        pass


class Assistant:
    def __init__(self, server, muted=False):
        self.history = History()
        self.server = server
        self.muted = muted
        self.voice_muted = False
        self.finishing = False
        self.token = 0
        self.closed = self.ready = self.orb_ready = False
        self.speech = self.task = self.archive = None
        self.state = 'Starting'
        self.phase = 'loading'
        self.build()

    def build(self):
        GLib.set_application_name('ALPHA ASSISTANT')
        Gtk.Window.set_default_icon_from_file(ICON)
        css = Gtk.CssProvider()
        css.load_from_path(str(HERE / 'style.css'))
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        win = self.win = Gtk.Window(title='ALPHA ASSISTANT')
        win.set_name('alpha')
        win.set_decorated(False)
        win.set_keep_above(True)
        win.set_resizable(False)
        win.set_accept_focus(False)
        win.set_focus_on_map(False)
        win.set_position(Gtk.WindowPosition.CENTER)
        win.set_app_paintable(True)
        visual = win.get_screen().get_rgba_visual()
        if visual:
            win.set_visual(visual)
        win.connect('delete-event', lambda *_: self.close())
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        card.set_name('card')
        win.add(card)
        bar = Gtk.Box(spacing=4)
        bar.set_name('bar')
        card.pack_start(bar, False, False, 0)
        drag = Gtk.EventBox()
        drag.set_visible_window(False)
        drag.set_above_child(True)
        drag.connect('button-press-event', self.drag)
        heading = Gtk.Box(spacing=4)
        drag.add(heading)
        bar.pack_start(drag, True, True, 0)
        badge = Gtk.Overlay()
        heading.pack_start(badge, False, False, 0)
        self.orb = WebKit2.WebView.new_with_context(WebKit2.WebContext.new_ephemeral())
        self.orb.set_background_color(Gdk.RGBA(0, 0, 0, 0))
        self.orb.set_size_request(96, 96)
        self.orb.set_valign(Gtk.Align.CENTER)
        self.orb.set_can_focus(False)
        self.orb.connect('load-changed', self.on_load)
        self.orb.connect('context-menu', lambda *_: True)
        code = (HERE / 'waveOrb.js').read_text()
        self.orb.load_html('''<!doctype html><meta charset="utf-8">
            <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
            <style>body {margin:0; overflow:hidden} canvas {display:block; width:100vw; height:100vh}</style>
            <canvas></canvas><script>''' + code + '''
            window.wave=createWaveOrb(document.querySelector('canvas'),{state:'loading',radius:0.8});
            </script>''', None)
        badge.add(self.orb)
        self.mark = logo(54)
        self.mark.set_halign(Gtk.Align.CENTER)
        self.mark.set_valign(Gtk.Align.CENTER)
        badge.add_overlay(self.mark)
        title = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        title.set_valign(Gtk.Align.CENTER)
        title.set_size_request(160, -1)
        title.add(label('ALPHA ASSISTANT', 'brand'))
        self.status = label('Starting', 'status')
        self.status.set_max_width_chars(17)
        title.add(self.status)
        heading.pack_start(title, True, True, 0)
        self.mic = button('microphone-sensitivity-high', 'Mute microphone · Alt+Z', self.mute)
        self.speaker = button('audio-volume-high', 'Mute ALPHA’s voice · Alt+X', self.mute_voice)
        self.abort = button('media-playback-stop', 'Stop current task', self.cancel)
        self.recent = button('document-open-recent', 'Search conversations', self.show_history)
        for b in [self.mic, self.speaker, self.abort, self.recent, button('window-close', 'End session · Alt+A', self.close)]:
            b.set_valign(Gtk.Align.CENTER)
            bar.add(b)
        self.caption = label('', 'caption')
        self.caption.set_max_width_chars(44)
        self.caption.set_lines(2)
        self.caption.set_ellipsize(Pango.EllipsizeMode.END)
        card.add(self.caption)
        self.scroller = Gtk.ScrolledWindow()
        self.scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.scroller.set_propagate_natural_height(True)
        self.scroller.set_max_content_height(290)
        self.output = label('', 'output')
        self.output.set_max_width_chars(43)
        self.output.set_selectable(True)
        self.scroller.add(self.output)
        card.add(self.scroller)
        self.review = Gtk.Box(spacing=8)
        self.review.set_name('review')
        for text, decision in [('Cancel', False), ('Allow once', True)]:
            b = Gtk.Button(label=text)
            if decision:
                b.set_name('allow')
            b.connect('clicked', lambda _, ok=decision: self.decide(ok))
            self.review.pack_start(b, True, True, 0)
        card.add(self.review)
        win.show_all()
        for item in (self.review, self.scroller, self.caption, self.abort):
            item.hide()
        self.update_controls()

    def drag(self, _widget, event):
        if event.button == 1:
            self.win.begin_move_drag(1, int(event.x_root), int(event.y_root), event.time)
            return True

    def on_load(self, _view, event):
        if event == WebKit2.LoadEvent.FINISHED:
            self.orb_ready = True
            self.animate('setState', self.phase)

    def animate(self, method, arg):
        if self.orb_ready and not self.closed:
            script = 'window.wave?.' + method + '(' + json.dumps(arg) + ')'
            self.orb.evaluate_javascript(script, -1, None, None, None, None, None)

    def update_controls(self):
        for control, muted, glyph, label, key in (
            (self.mic, self.muted, 'microphone-sensitivity', 'microphone', 'Z'),
            (self.speaker, self.voice_muted, 'audio-volume', 'ALPHA’s voice', 'X'),
        ):
            icon(control, glyph + ('-muted' if muted else '-high'))
            tip = ('Unmute' if muted else 'Mute') + f' {label} · Alt+{key}'
            control.set_tooltip_text(tip)
            control.get_accessible().set_name(tip)
            control.set_name('muted' if muted else 'audio-on')

    def show(self, state, phase):
        self.state, self.phase = state, phase
        silent_reply = phase == 'speaking' and self.voice_muted
        self.status.set_text('Voice muted' if silent_reply else state)
        self.mark.set_opacity(0.58 if phase == 'off' or silent_reply else 1)
        self.animate('setState', 'idle' if silent_reply else phase)
        self.animate('setBands', {})
        self.abort.set_visible(bool(self.task) or phase in ('speaking', 'thinking', 'acting'))
        self.recent.set_sensitive(not self.task and not self.finishing and phase != 'speaking')

    def display(self, text, feedback=None):
        style = self.output.get_style_context()
        for name in ('result', 'error'):
            style.remove_class(name)
        if feedback:
            style.add_class(feedback)
        self.output.set_text(text)
        self.scroller.set_visible(bool(text))
        self.scroller.get_vadjustment().set_value(0)

    def spawn(self, command, worker):
        proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                text=True, start_new_session=True, cwd=HERE)
        setattr(self, worker, proc)

        def read_events():
            for line in proc.stdout:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                GLib.idle_add(self.message, worker, proc, event)
            proc.wait()
            GLib.idle_add(self.message, worker, proc, {'event': 'exit'})

        threading.Thread(target=read_events, daemon=True).start()
        return proc

    def audio(self, cmd, text=''):
        self.token += 1
        if self.speech:
            write(self.speech, {'token': self.token, 'cmd': cmd, 'text': text})

    def listen(self):
        if self.closed or self.task or not self.ready:
            return
        self.finishing = False
        if self.muted or self.archive:
            self.show('Muted' if self.muted else 'Paused', 'off')
            self.audio('pause')
        else:
            self.show('Listening', 'listening')
            self.audio('listen')

    def mute(self):
        self.muted = not self.muted
        self.update_controls()
        if self.task or self.phase == 'speaking' or self.archive or self.finishing:
            return
        if not self.speech:
            self.start_speech()
        if self.ready and self.muted:
            # Keep accepting the last transcript until the recorder acknowledges
            # the cutoff. Even a quick unmute must not lose the current prompt.
            self.finishing = True
            self.show('Mic muted', 'off')
            write(self.speech, {'cmd': 'finish', 'token': self.token})
        else:
            self.listen()

    def mute_voice(self):
        self.voice_muted = not self.voice_muted
        self.update_controls()
        if self.phase == 'speaking':
            write(self.speech, {'cmd': 'voice', 'muted': self.voice_muted})
            self.show(self.state, self.phase)

    def cancel(self):
        stop(self.task)
        self.task = None
        self.review.hide()
        self.display('Stopped.')
        self.listen()

    def ask(self, text):
        if self.task or self.closed:
            return
        self.audio('pause')
        self.caption.set_text(text)
        self.caption.show()
        self.display('')
        proc = self.spawn([sys.executable, str(HERE / 'engine.py')], 'task')
        self.show('Thinking', 'thinking')
        write(proc, {'question': text, 'session': self.history.session})

    def decide(self, ok):
        self.review.hide()
        if self.task:
            self.show('Working', 'acting')
            self.display('')
            write(self.task, 'allow' if ok else 'deny')

    def message(self, worker, proc, data):
        if self.closed or proc is not getattr(self, worker):
            return
        event = data['event']
        if event == 'exit':
            setattr(self, worker, None)
            self.review.hide()
            if worker == 'speech':
                self.ready = False
                self.finishing = False
                self.muted = True
                self.update_controls()
                self.show('Audio offline', 'error')
                self.display('Check audio setup and speech models. Press Alt+Z to retry.', 'error')
            else:
                self.display('The task stopped unexpectedly. Please try again.', 'error')
                self.listen()
            return
        if worker == 'speech':
            if event == 'ready':
                self.ready = True
                self.listen()
            elif data.get('token') != self.token:
                return
            elif event == 'text' and (self.finishing or not self.muted):
                self.finishing = False
                if data['text']:
                    self.ask(data['text'])
                else:
                    self.listen()
            elif self.finishing and event in ('level', 'listening', 'decoding'):
                if event == 'decoding':
                    self.show('Transcribing', 'thinking')
                return
            elif event == 'level':
                self.animate('setBands', dict.fromkeys(['low', 'mid', 'high', 'all'], data['value']))
            elif event == 'decoding':
                self.show('Transcribing', 'thinking')
            elif event == 'listening':
                self.show('Listening', 'listening')
            elif event == 'spoken':
                if not data['ok']:
                    self.display(self.output.get_text() + '\nAudio playback failed. Check Sound settings.', 'error')
                self.listen()
            elif event == 'error':
                self.finishing = False
                self.muted = True
                self.update_controls()
                self.show('Mic offline', 'error')
                self.display(data['text'], 'error')
            return
        if event == 'state':
            self.show(data['text'], 'thinking' if data['text'] == 'Thinking' else 'acting')
        elif event == 'approve':
            self.show('Review', 'acting')
            self.display(data['title'] + '\n\n' + data['detail'])
            self.review.show()
        elif event in ('result', 'error'):
            self.task = None
            self.review.hide()
            self.display('\n\n'.join(filter(None, [data['text'], data.get('detail')])), event)
            if self.ready and not self.voice_muted:
                self.show('Speaking', 'speaking')
                self.audio('speak', data['text'])
            else:
                self.listen()

    def show_history(self):
        if self.archive:
            self.archive.present()
            return
        view = self.archive = Gtk.Window(title='ALPHA · Conversations', transient_for=self.win)
        view.set_name('archive')
        view.set_default_size(520, 480)
        header = Gtk.HeaderBar(title='Conversations', show_close_button=True)
        header.pack_start(logo(44))
        view.set_titlebar(header)
        self.listen()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=18)
        view.add(box)
        search = Gtk.SearchEntry(placeholder_text='Search conversations on this laptop')
        box.add(search)
        scroll = Gtk.ScrolledWindow()
        box.pack_start(scroll, True, True, 0)
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        scroll.add(rows)

        def resume(_btn, session, q, a):
            self.history.session = session
            self.caption.set_text(q)
            self.caption.show()
            self.display(a)
            view.destroy()

        def forget(_btn, session):
            dialog = Gtk.MessageDialog(transient_for=view, modal=True, buttons=Gtk.ButtonsType.OK_CANCEL,
                                       text='Delete this whole conversation from ALPHA history?')
            dialog.set_name('confirm')
            if dialog.run() == Gtk.ResponseType.OK:
                self.history.forget(session)
                refresh()
            dialog.destroy()

        def refresh(*_):
            for row in rows.get_children():
                row.destroy()
            for session, date, q, a in self.history.search(search.get_text()):
                top = Gtk.Box(spacing=8)
                top.pack_start(label(date, 'timestamp'), True, True, 0)
                for name, func, params in [('Resume', resume, (session, q, a)), ('Delete', forget, (session,))]:
                    b = Gtk.Button(label=name)
                    b.connect('clicked', func, *params)
                    top.add(b)
                rows.add(top)
                for value, name in [(q, 'question'), (a, 'answer')]:
                    line = label(value, name)
                    line.set_selectable(True)
                    line.set_max_width_chars(50)
                    rows.add(line)
            if not rows.get_children():
                rows.add(label('No conversations found.', 'answer'))
            rows.show_all()

        def finish(*_):
            self.archive = None
            self.listen()

        view.connect('destroy', finish)
        search.connect('search-changed', refresh)
        refresh()
        view.show_all()
        view.present()

    def control(self, *_):
        with self.server.accept()[0] as client:
            client.settimeout(0.3)
            try:
                command = client.recv(32).decode()
                if command in ('stop', 'toggle'):
                    client.sendall(b'Off')
                    self.close()
                    return False
                if command == 'mute':
                    self.mute()
                if command == 'mute-voice':
                    self.mute_voice()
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
            stop(self.task)
            stop(self.speech)
            self.win.destroy()
            Gtk.main_quit()
        return False

    def start_speech(self):
        try:
            self.spawn([str(DATA / 'venv/bin/python'), str(HERE / 'speech.py')], 'speech')
        except FileNotFoundError:
            self.show('Setup needed', 'error')
            self.display('Run the installer to set up the local speech engine.', 'error')

    def run(self):
        GLib.io_add_watch(self.server.fileno(), GLib.PRIORITY_DEFAULT, GLib.IO_IN, self.control)
        for sig in [signal.SIGTERM, signal.SIGINT]:
            GLib.unix_signal_add(GLib.PRIORITY_HIGH, sig, self.close)
        self.start_speech()
        Gtk.main()
