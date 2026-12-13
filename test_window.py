"""Run manually under GNOME. No microphone, network or user data required."""

import os
import socket
import tempfile


def smoke():
    with tempfile.TemporaryDirectory() as data, socket.socket() as server:
        os.environ.update(XDG_DATA_HOME=data, XDG_CONFIG_HOME=data)
        if os.environ.get('DISPLAY'):
            os.environ['GDK_BACKEND'] = 'x11'
        from window import Assistant, GLib, Gtk
        from workspace import PAGES
        a = Assistant(server, True)
        passed = []

        def check():
            a.orb.evaluate_javascript('typeof window.wave', -1, None, None, None, report, None)

        def report(view, result, *_):
            try:
                assert view.evaluate_javascript_finish(result).to_string() == 'object'
                width, height = a.win.get_size()
                x, y = a.win.get_position()
                print('Orb ready', width, height, 'at', x, y)
                assert width < 400 and height < 100
                if os.environ.get('GDK_BACKEND') == 'x11':
                    display = a.win.get_display()
                    area = (display.get_primary_monitor() or display.get_monitor(0)).get_workarea()
                    assert abs(x + width/2 - area.x - area.width/2) <= 2 and abs(y - area.y - 8) <= 2
                a.history.add('What is seven times six?', '42')
                a.history.teach('review', 'Ask a question')
                a.history.remember('A project note')
                a.open('chat')
                a.app.catalog = {'chat':['main/model'], 'image':['media/image'], 'video':['media/video']}
                a.app.composer.get_buffer().set_text('Keep this draft')
                for page in PAGES:
                    a.open(page)
                    assert a.app.page == page
                a.open('chat')
                assert a.app.composer.get_buffer().get_char_count() == len('Keep this draft')
                a.set_pref('theme', 'Midnight')
                a.set_pref('logo', 'Original glow')
                a.set_pref('motion', 'Still')
                a.set_pref('project', 'Second')
                assert not a.history.notes() and not a.history.context()
                print('Workspace pages opened:', len(PAGES))
                a.app.win.hide()
                a.set_pref('showReply',False)
                a.ask('Type first')
                a.ask('Type second')
                a.ask('What time is it?')
                assert a.focus.state == 'Queued'
                GLib.timeout_add(40, approvals)
            except BaseException:
                a.close()
                raise

        def approvals():
            if len(a.queue.reviews) != 2:
                return True
            assert a.review.get_visible() and a.reply.get_visible()
            first, second = a.queue.reviews
            assert a.caption.get_text() == first.question
            a.queue.cancel(first)
            assert a.focus.proc and a.caption.get_text() == second.question
            a.decide(False)
            GLib.timeout_add(40, completed)

        def completed():
            if a.queue.active:
                return True
            assert a.focus.state == 'Completed' and not a.review.get_visible()
            assert not a.reply.get_visible()
            a.set_pref('showReply',True)
            assert a.prompt.get_visible() and a.reply.get_visible()
            assert a.caption.get_text() == 'What time is it?'
            assert a.output.get_text().startswith('It’s')
            a.focus.result += '\nDetails for this session only'
            a.open('chat')
            replies = [box.get_children()[3].get_text() for box in a.app.rows.get_children()]
            assert a.focus.result in replies
            assert 'Details for this session only' not in str(a.history.context())
            passed.append(True)
            a.close()

        GLib.timeout_add(1800, check)
        GLib.timeout_add(12000, a.close)
        Gtk.main()
        assert passed, 'Window or orb failed to load'
        print('Concurrent approvals, cancellation, queue and reply visibility passed.')


if __name__ == '__main__':
    smoke()
