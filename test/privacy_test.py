"""The index is authoritative in a checkout. In a clean export all source files are read."""
import unittest
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import release_tree as tree


class Publication(unittest.TestCase):
    def test_all_tracked_files(self):
        self.assertGreater(tree.check_working_tree(), 0)

    def test_personal_information_is_rejected(self):
        address = 'name' + chr(64) + 'example.invalid'
        for value in (address, '/ho' + 'me/user', 'Q' + ':' + chr(92) + 'folder', 'Private' + 'Place'):
            with self.subTest(size=len(value)):
                for enc in ('utf8', 'utf-16-le', 'utf-16-be'):
                    self.assertTrue(tree.inspect('code.py', value.encode(enc), ('privateplace',)))
                self.assertTrue(tree.inspect(value, b'', ('privateplace',)))
        self.assertIsNone(tree.inspect('docs/example.md', b'https://example.org', ('privateplace',)))

    def test_no_user_data_or_binary_models(self):
        for entry in ['model.onnx', 'session.fuga', 'sample.flac', 'config.local.json', '../file', '.git/config']:
            self.assertTrue(tree.inspect(entry, b'', ()))
