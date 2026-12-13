import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import desktop
import engine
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
                                ('write', 'notes.txt'), ('clipboard', ''), ('screen', '')]:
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


if __name__ == '__main__':
    unittest.main()
