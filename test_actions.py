import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import desktop
import engine
import integrations
import preferences
import screen
from history import History


class Actions(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name)
        self.root = self.base / 'Projects'
        self.root.mkdir()
        self.h = History(self.base / 'test.sqlite')
        self.addCleanup(self.h.db.close)
        roots = patch.object(desktop, 'ROOTS', (self.root,))
        roots.start()
        self.addCleanup(roots.stop)

    def test_history_stays_separate_until_resumed(self):
        self.h.add('Buy tomatoes', 'Saved.')
        previous = self.h.session
        self.h.session = 'second'
        self.h.add('Coffee?', 'Yes.')
        self.assertEqual(self.h.context(), [['Coffee?', 'Yes.']])
        self.assertEqual(self.h.search('tomato', previous=True)[0][0], previous)
        self.h.session = previous
        self.assertEqual(self.h.context()[0][0], 'Buy tomatoes')
        self.h.forget(previous)
        self.assertFalse(self.h.search('tomato'))

    def test_fast_commands_and_multi_step_requests(self):
        with patch('engine.choose', side_effect=AssertionError('Unexpected model request')):
            with patch('desktop.checked') as command, patch('engine.send'):
                engine.turn('Alpha, set the volume to 35 percent.', self.h)
                command.assert_called_once_with(['wpctl', 'set-volume', '@DEFAULT_AUDIO_SINK@', '35%'])
            self.assertEqual(engine.local('Open my downloads folder.'),
                             {'action': 'folder', 'value': '~/Downloads'})
            self.assertEqual(engine.local('Find files with invoice in their name.')['value'], 'invoice')
            self.assertIsNone(engine.local('Open Files and search for my notes.'))
            self.assertIsNone(engine.local('Open YouTube and play the next song.'))

    def test_path_and_approval(self):
        outside = self.base / 'private'
        outside.write_text('Original')
        (self.root / 'shortcut').symlink_to(outside)
        for path in ('shortcut', '../private'):
            with self.assertRaises(engine.Declined):
                desktop.perform({'action': 'write', 'value': path, 'text': 'Replace'}, self.refuse)
        self.assertEqual(outside.read_text(), 'Original')

    @staticmethod
    def refuse(title, detail):
        raise engine.Declined

    def test_no_action_before_consent(self):
        with patch('desktop.subprocess.run') as run:
            for kind, value in [('terminal', 'pwd'), ('type', 'example'), ('key', 'enter'),
                                 ('write', 'notes.txt'), ('clipboard', ''), ('screen', ''),
                                 ('install','org.gnome.Calculator'), ('document','demo.pdf')]:
                with self.assertRaises(engine.Declined):
                    desktop.perform({'action': kind, 'value': value, 'text': 'draft'}, self.refuse)
            run.assert_not_called()
            self.assertFalse((self.root / 'notes.txt').exists())

    def test_file_not_sent_before_review(self):
        (self.root / 'test.txt').write_text('Private document')
        with patch('engine.choose', return_value={'action': 'read', 'value': 'test.txt'}) as model, \
             patch('engine.approve', side_effect=engine.Declined), patch('engine.send'):
            with self.assertRaises(engine.Declined):
                engine.turn('Read test.txt', self.h)
            self.assertEqual(model.call_count, 1)
            self.assertNotIn('Private document', str(model.call_args))

    def test_approved_write_and_search(self):
        path = self.root / 'notes.txt'
        desktop.perform({'action': 'write', 'value': 'notes.txt', 'text': 'first draft'}, lambda *_: None)
        self.assertEqual(path.read_text(), 'first draft')
        self.assertEqual(desktop.find_files('notes'), [str(path)])

    def test_project_recall_and_shared_notes(self):
        self.h.switch('University')
        self.h.add('Database indexing', 'Use a B-tree.')
        self.h.remember('I study databases')
        self.h.remember('Brief answers', shared=True)
        self.h.switch('Work')
        self.assertEqual(self.h.relevant('database'), ['Brief answers'])
        self.assertFalse(self.h.recall('database'))
        self.h.switch('University')
        self.assertEqual(self.h.recall('database')[0][1], 'Use a B-tree.')
        self.h.remember('Only evenings', note_id=self.h.notes()[1][0])
        self.assertIn('Only evenings', self.h.relevant('study'))
        self.h.remove_note(self.h.notes()[1][0])
        self.assertEqual(self.h.relevant('study'), ['Brief answers'])

    def test_skill_and_screen_context(self):
        prefs = preferences.defaults()
        engine.turn('Teach a skill called review: Quiz me on this topic.', self.h, prefs)
        with patch('engine.choose', return_value={'action':'answer','say':'Ready'}) as model, patch('engine.send') as send:
            engine.turn('@review databases', self.h, prefs, 'private window')
            req = model.call_args.args[0]
            self.assertEqual(req['skill'], 'Quiz me on this topic.')
            self.assertNotIn('visible_labels', req)
            engine.turn('Explain databases', self.h, prefs | {'screen':'Live window'}, 'public window')
            self.assertEqual(model.call_args.args[0]['visible_labels'], 'public window')
            self.assertNotIn('marker', [c.args[0] for c in send.call_args_list])
        with patch('engine.choose', return_value={'action':'screen'}), patch('engine.send'), patch('desktop.perform') as perform:
            with self.assertRaises(ValueError):
                engine.turn('Explain databases', self.h, prefs)
            perform.assert_not_called()
        self.assertIsNone(screen.target_for('Explain my screen'))
        self.assertEqual(screen.target_for('Please point to the Save button.'), 'Save')
        with patch('screen.locate',return_value=(4,5,6,7)), patch('engine.send') as send:
            engine.turn('Ping Save', self.h, prefs)
            send.assert_called_with('marker', box=(4,5,6,7), dimensions=None, mode='Ping')
        data = 'head\n5\t1\t1\t1\t1\t1\t30\t42\t20\t16\t99\tSave\n'
        self.assertEqual(screen.ocr_match(data, 'Save'), (30, 42, 20, 16))
        with self.assertRaises(ValueError):
            screen.ocr_match(data + data, 'Save')

    def test_routing_fallback_and_drafts(self):
        prefs = preferences.defaults() | {'model':'main/reason', 'fast':'quick/simple'}
        with patch('engine.api', side_effect=[ValueError(), {'text':'{"action":"answer","say":"42"}'}]) as api, patch('engine.send'):
            self.assertEqual(engine.turn('Seven times six?', self.h, prefs)[0], '42')
            self.assertEqual([c.args[1]['model'] for c in api.call_args_list], ['quick/simple','main/reason'])
        self.assertEqual(preferences.route(prefs, 'Explain quantum mechanics.'), 'main/reason')
        draft = integrations.parse('Draft an email: Meeting at 10 & lunch')
        with patch('desktop.Gio.AppInfo.launch_default_for_uri') as launch:
            with self.assertRaises(engine.Declined):
                integrations.run(draft,prefs,self.refuse,engine.api)
            launch.assert_not_called()
        self.assertIn('body=Meeting+at+10+%26+lunch',draft[2])


if __name__ == '__main__':
    unittest.main()
