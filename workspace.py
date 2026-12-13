"""The expandable application. All worker actions use the floating controller's session."""

from widgets import Gdk, Gtk, action, button, column, label, logo, scroll
from gi.repository import GLib

import preferences
from settings import Settings

PAGES = {
    'chat': ('Chat', 'user-available'), 'history': ('History', 'document-open-recent'),
    'tasks': ('Tasks', 'view-list'), 'memory': ('Memory', 'bookmark-new'),
    'skills': ('Skills', 'applications-engineering'), 'voice': ('Voice', 'audio-input-microphone'),
    'appearance': ('Appearance', 'applications-graphics'), 'integrations': ('Integrations', 'network-wired'),
    'settings': ('Settings', 'emblem-system'),
}


def clear(widget):
    for child in widget.get_children():
        child.destroy()


def row(title, *controls, name='row'):
    box = Gtk.Box(spacing=10)
    box.set_name(name)
    box.pack_start(title, True, True, 0)
    for control in controls:
        box.add(control)
    return box


def copyable(text, name):
    widget = label(text, name, 65)
    widget.set_selectable(True)
    return widget


def text_of(view):
    buf = view.get_buffer()
    return buf.get_text(*buf.get_bounds(), True)


class Workspace:
    def __init__(self, owner):
        self.owner = owner
        self.history = owner.history
        self.nav = {}
        self.page = None
        self.catalog = {}
        self.draft = ''
        self.options = Settings(self)
        win = self.win = Gtk.Window(title='ALPHA Assistant')
        win.set_name('archive')
        win.set_default_size(960, 640)
        win.set_position(Gtk.WindowPosition.CENTER)
        win.connect('delete-event', lambda widget, _: widget.hide_on_delete())
        win.connect('hide', lambda *_: owner.refresh() if not owner.closed else None)
        win.connect('key-press-event', self.shortcut)
        header = Gtk.HeaderBar(show_close_button=True)
        header.set_custom_title(label('ALPHA   /   ASSISTANT', 'wordmark'))
        header.pack_start(button('window-minimize', 'Collapse to panel · Esc', win.hide))
        self.state = label('', 'metadata', 24, 1)
        header.pack_end(self.state)
        win.set_titlebar(header)
        layout = Gtk.Box()
        win.add(layout)
        sidebar = column('sidebar', 3)
        sidebar.set_size_request(195, -1)
        layout.add(sidebar)
        self.badge = Gtk.Box(spacing=8)
        self.badge.set_name('signature')
        self.brand()
        sidebar.add(self.badge)
        for page, (title, glyph) in PAGES.items():
            if page in ('chat', 'voice'):
                sidebar.add(label('WORKSPACE' if page == 'chat' else 'PREFERENCES', 'group'))
            control = Gtk.Button()
            control.set_name('nav')
            inside = Gtk.Box(spacing=12)
            inside.add(Gtk.Image.new_from_icon_name(glyph + '-symbolic', Gtk.IconSize.BUTTON))
            inside.add(label(title, 'nav-title'))
            control.add(inside)
            control.connect('clicked', lambda _, p=page: self.open(p))
            self.nav[page] = control
            sidebar.add(control)
        sidebar.pack_end(action('Quit ALPHA    Alt+A', owner.close, 'quit'), False, False, 0)
        body = column('body', 12)
        layout.pack_start(body, True, True, 0)
        self.title = label('', 'page-title')
        self.project = action('', self.choose_project, 'project')
        self.extra = Gtk.Box(spacing=8)
        body.add(row(self.title, self.extra, self.project, name='heading'))
        self.message = label('', 'notice', 60)
        self.message.set_no_show_all(True)
        body.add(self.message)
        self.content = column(gap=12)
        body.pack_start(self.content, True, True, 0)
        layout.show_all()
        header.show_all()

    def brand(self):
        clear(self.badge)
        self.badge.add(logo(54, self.owner.prefs['logo']))
        self.badge.add(label('ALPHA', 'signature-text'))
        self.badge.show_all()

    def shortcut(self, _, event):
        if event.keyval == Gdk.KEY_Escape:
            self.win.hide()
            return True
        if event.keyval == Gdk.KEY_n and event.state & Gdk.ModifierType.CONTROL_MASK:
            self.new_chat()
            return True
        return False

    def notice(self, text):
        self.message.set_text(text)
        self.message.set_visible(bool(text))

    def confirm(self, text):
        dialog = Gtk.MessageDialog(transient_for=self.win, modal=True, buttons=Gtk.ButtonsType.OK_CANCEL, text=text)
        dialog.set_name('confirm')
        ok = dialog.run() == Gtk.ResponseType.OK
        dialog.destroy()
        return ok

    def status(self):
        current = self.owner
        self.state.set_text(('Mic muted' if current.muted else current.state) +
                            ('   ·   Voice muted' if current.voice_muted else ''))
        if self.page == 'chat':
            self.transcript.set_text(current.partial)
            self.transcript.set_visible(bool(current.partial))

    def open(self, page):
        if self.page == 'chat':
            self.draft = text_of(self.composer)
        self.page = page
        self.notice('')
        clear(self.content)
        clear(self.extra)
        self.title.set_text(PAGES[page][0])
        self.project.set_label(self.history.project[:26] + '   ▾')
        self.project.set_tooltip_text('Switch or create a project')
        for key, control in self.nav.items():
            control.set_name('current' if page == key else 'nav')
        if page == 'chat':
            self.chat()
        else:
            self.rows = column('rows', 12)
            self.pane = scroll(self.rows)
            if page == 'history':
                self.search = Gtk.SearchEntry(placeholder_text='Search this project’s conversations')
                self.search.connect('search-changed', lambda *_: self.list_history() if self.page == 'history' else None)
                self.content.add(self.search)
                self.list_history()
            elif page == 'tasks':
                self.list_tasks()
            elif page in ('skills', 'memory'):
                self.library()
            else:
                self.options.page(page, self.rows)
            self.content.pack_start(self.pane, True, True, 0)
        self.extra.show_all()
        self.content.show_all()
        self.win.present()
        self.status()
        if page == 'chat':
            self.composer.grab_focus()
        elif page == 'history':
            self.search.grab_focus()

    def choose_project(self):
        dialog = Gtk.Dialog(title='Switch project', transient_for=self.win, modal=True)
        dialog.set_name('confirm')
        dialog.add_buttons('Cancel', Gtk.ResponseType.CANCEL, 'Open project', Gtk.ResponseType.OK)
        area = dialog.get_content_area()
        area.set_margin_start(20)
        area.set_margin_end(20)
        area.set_spacing(12)
        area.add(label('Choose a project or enter a new name.', 'hint'))
        select = Gtk.ComboBoxText.new_with_entry()
        for name in self.history.projects():
            select.append_text(name)
        entry = select.get_child()
        entry.set_text(self.history.project)
        entry.set_max_length(64)
        entry.set_activates_default(True)
        dialog.set_default_response(Gtk.ResponseType.OK)
        area.add(select)
        dialog.show_all()
        if dialog.run() == Gtk.ResponseType.OK and entry.get_text().strip() != self.history.project:
            try:
                self.owner.set_pref('project', entry.get_text())
                if self.page == 'chat':
                    self.composer.get_buffer().set_text('')
                self.draft = ''
                self.open(self.page)
            except (ValueError, OSError) as error:
                self.notice(str(error))
        dialog.destroy()

    def new_chat(self):
        self.history.switch(self.history.project)
        self.owner.focus = None
        self.open('chat')
        self.owner.refresh()

    def chat(self):
        self.extra.add(action('New chat', self.new_chat))
        self.rows = column('rows', 14)
        self.pane = scroll(self.rows)
        self.content.pack_start(self.pane, True, True, 0)
        self.transcript = label('', 'live', 60, 3)
        self.content.add(self.transcript)
        composer = Gtk.Box(spacing=8)
        composer.set_name('composer')
        self.composer = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False)
        self.composer.get_accessible().set_name('Message ALPHA')
        self.composer.get_buffer().set_text(self.draft)
        self.composer.connect('key-press-event', self.send_key)
        entry = scroll(self.composer, 132)
        entry.set_min_content_height(52)
        composer.pack_start(entry, True, True, 0)
        composer.add(button('audio-input-microphone', 'Toggle microphone · Alt+Z', self.owner.mute))
        composer.add(action('Send   ↵', self.send, 'allow'))
        self.content.add(composer)
        self.content.add(label('Enter to send     /     Shift+Enter for a new line     /     @ to use a skill', 'hint'))
        self.list_chat()

    def send_key(self, _, event):
        if event.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and not event.state & Gdk.ModifierType.SHIFT_MASK:
            self.send()
            return True
        return False

    def send(self):
        text = text_of(self.composer).strip()
        if text:
            self.composer.get_buffer().set_text('')
            self.owner.ask(text)
            self.composer.grab_focus()

    def compose(self, text):
        self.open('chat')
        self.composer.get_buffer().set_text(text)
        self.composer.grab_focus()

    def list_chat(self):
        clear(self.rows)
        recent = [t for t in self.owner.queue.items if t.session == self.history.session]
        live = {t.row:t for t in recent if t.row is not None}
        for row_id, question, answer in self.history.chat():
            task = live.get(row_id)
            if task:
                self.exchange(task.question, task.result)
            else:
                self.exchange(question, answer)
        for task in recent:
            if not task.done or task.state != 'Completed':
                self.exchange(task.question, task.result or task.state, task)
        if not self.rows.get_children():
            welcome = column('welcome', 10, valign=Gtk.Align.CENTER)
            welcome.add(label('What are we working on?', 'welcome-title'))
            welcome.add(label('Type a request below or speak when the microphone is on.', 'hint', 56))
            for text in ('Explain a concept from my lecture notes', 'Find files with syllabus in their names',
                         'Teach a skill called review: Quiz me one question at a time'):
                choice = action(text, lambda t=text: self.compose(t), 'example')
                choice.get_child().set_xalign(0)
                welcome.add(choice)
            self.rows.pack_start(welcome, True, True, 0)
        self.rows.show_all()
        pane = self.pane
        def bottom():
            if pane is self.pane and not self.owner.closed:
                adj = pane.get_vadjustment()
                adj.set_value(adj.get_upper() - adj.get_page_size())
        GLib.idle_add(bottom)

    def exchange(self, question, answer, task=None):
        pair = column('exchange', 8)
        pair.add(label('YOU', 'speaker'))
        pair.add(copyable(question, 'question'))
        pair.add(label('ALPHA', 'eyebrow'))
        pair.add(copyable(answer, 'answer'))
        if task and not task.done:
            pair.add(row(label('Review the floating panel.' if task.review else '', 'hint'),
                         action('Cancel', lambda: self.owner.queue.cancel(task))))
        self.rows.add(pair)

    def changed(self, task):
        if not self.win.get_visible():
            return
        if self.page == 'tasks':
            self.list_tasks()
        elif self.page == 'chat' and task.session == self.history.session:
            self.list_chat()
        elif self.page == 'history' and task.done:
            self.list_history()
        elif self.page in ('memory', 'skills') and task.done:
            self.library()

    def list_tasks(self):
        clear(self.rows)
        queue = self.owner.queue
        self.rows.add(label(f"{len(queue.active)} active   /   Up to {self.owner.prefs['parallel']} running at once", 'hint'))
        for task in reversed(queue.items):
            box = column('exchange', 9)
            controls = []
            if not task.done:
                controls.append(action('Cancel', lambda t=task: queue.cancel(t)))
            if task.review:
                controls.append(action('Allow once', lambda t=task: queue.decide(t, True), 'allow'))
            box.add(row(label(task.settings['project'] + '   /   ' + task.state, 'eyebrow', 34), *controls))
            box.add(copyable(task.question, 'question'))
            if task.review:
                box.add(copyable(task.review['title'] + '\n' + task.review['detail'], 'answer'))
            if task.result:
                box.add(copyable(task.result, 'answer'))
            self.rows.add(box)
        if not queue.items:
            self.rows.add(label('Requests from chat and voice appear here while ALPHA is running.', 'hint', 60))
        self.rows.show_all()

    def list_history(self):
        clear(self.rows)
        for session, date, q, a in self.history.search(self.search.get_text()):
            pair = column('exchange', 8)
            pair.add(row(label(date, 'timestamp'), action('Resume', lambda s=session: self.resume(s)),
                         action('Delete', lambda s=session: self.forget(s))))
            pair.add(copyable(q, 'question'))
            pair.add(copyable(a, 'answer'))
            self.rows.add(pair)
        if not self.rows.get_children():
            self.rows.add(label('No matching conversations in this project.', 'hint'))
        self.rows.show_all()

    def resume(self, session):
        self.history.session = session
        self.owner.focus = None
        self.open('chat')

    def forget(self, session):
        if self.confirm('Delete this entire conversation from ALPHA?'):
            queue = self.owner.queue
            for task in list(queue.active):
                if task.session == session:
                    queue.cancel(task)
            queue.items[:] = [t for t in queue.items if t.session != session]
            if self.owner.focus and self.owner.focus.session == session:
                self.owner.focus = None
            self.history.forget(session)
            self.list_history()
            self.owner.refresh()

    def library(self):
        clear(self.rows)
        clear(self.extra)
        memory = self.page == 'memory'
        self.extra.add(action('Add memory' if memory else 'New skill', self.edit, 'allow'))
        self.extra.show_all()
        if memory:
            self.rows.add(label('Say “Remember that …” or add a note. Project memories stay in this project unless you share them.', 'hint', 60))
            self.options.field(self.rows, 'memory', 'Use saved memories')
            self.options.field(self.rows, 'recall', 'Recall related conversations in this project')
            for identity, project, body in self.history.notes():
                self.record(identity, body, project)
        else:
            self.rows.add(label('Type @name in chat, or say “Teach a skill called review, quiz me on my notes.”', 'hint', 60))
            for name, body in self.history.skills().items():
                self.record(name, body, '')
            self.options.field(self.rows, 'skills', 'Discover OpenCode skills', reload=True)
            if self.owner.prefs['skills']:
                for name in preferences.skill_files():
                    self.rows.add(row(label('@' + name, 'question', 35),
                                      action('Use in chat', lambda n=name: self.compose('@' + n + ' '))))
        self.rows.show_all()

    def record(self, identity, body, project):
        memory = self.page == 'memory'
        def remove():
            if self.confirm('Delete this memory?' if memory else 'Delete this skill?'):
                if memory:
                    self.history.remove_note(identity)
                else:
                    self.history.remove_skill(identity)
                self.library()
        title = (project or 'All projects') if memory else '@' + identity
        controls = [action('Edit', lambda: self.edit(identity, body, project is None)), action('Delete', remove)]
        if not memory:
            controls.insert(0, action('Use', lambda: self.compose(title + ' ')))
        box = column('exchange', 6)
        box.add(row(label(title, 'eyebrow', 30), *controls))
        box.add(copyable(body, 'answer'))
        self.rows.add(box)

    def edit(self, identity=None, body='', shared=False):
        memory = self.page == 'memory'
        dialog = Gtk.Dialog(title='Memory' if memory else 'Skill', transient_for=self.win, modal=True)
        dialog.set_name('confirm')
        dialog.set_default_size(460, 300)
        dialog.add_buttons('Cancel', Gtk.ResponseType.CANCEL, 'Save', Gtk.ResponseType.OK)
        area = dialog.get_content_area()
        area.set_spacing(10)
        area.set_border_width(18)
        if memory:
            scope = Gtk.CheckButton(label='Share with all projects', active=shared)
            area.add(scope)
        else:
            name = Gtk.Entry(placeholder_text='Skill name without spaces', text=identity or '', editable=not identity)
            area.add(name)
        editor = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR)
        editor.get_buffer().set_text(body)
        area.pack_start(scroll(editor), True, True, 0)
        problem = label('', 'notice', 45)
        area.add(problem)
        dialog.show_all()
        while dialog.run() == Gtk.ResponseType.OK:
            try:
                if memory:
                    self.history.remember(text_of(editor), scope.get_active(), identity)
                else:
                    key = name.get_text().strip().casefold()
                    if not identity and key in self.history.skills():
                        raise ValueError('That skill exists. Use Edit to change it.')
                    self.history.teach(key, text_of(editor))
                self.library()
                break
            except ValueError as error:
                problem.set_text(str(error))
        dialog.destroy()
