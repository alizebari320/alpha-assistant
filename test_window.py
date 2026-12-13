"""Run manually under GNOME. No microphone, network or user data required."""

import os
import socket
import tempfile


def smoke():
    with tempfile.TemporaryDirectory() as data, socket.socket() as server:
        os.environ['XDG_DATA_HOME'] = data
        from window import Assistant, GLib, Gtk
        a = Assistant(server, True)
        passed = []

        def check():
            a.show('Listening', 'listening')
            a.display('Ready for your next question.')
            a.orb.evaluate_javascript('typeof window.wave', -1, None, None, None, report, None)

        def report(view, result, *_):
            try:
                assert view.evaluate_javascript_finish(result).to_string() == 'object'
                assert a.win.get_size().width < 600
                print('Orb ready', a.win.get_size())
                a.history.add('What is seven times six?', '42')
                a.show_history()
                a.archive.destroy()
                a.message('task', None, {'event': 'approve', 'title': 'Test', 'detail': 'Preview'})
                assert a.review.get_visible()
                passed.append(True)
            finally:
                a.close()

        GLib.timeout_add(1800, check)
        GLib.timeout_add(7000, a.close)
        Gtk.main()
        assert passed, 'Window or orb failed to load'
        print('History and approval preview passed.')


if __name__ == '__main__':
    smoke()
