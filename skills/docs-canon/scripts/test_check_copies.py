from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

import check_copies


class CheckCopiesTests(unittest.TestCase):
    def test_recognizes_new_and_old_synced_names(self):
        with TemporaryDirectory() as temp:
            synced = Path(temp)
            expected = [synced / 'account' / name for name in ('docs-canon', 'canon', 'canonical')]
            for folder in (*expected, synced / 'account' / 'unrelated'):
                folder.mkdir(parents=True)

            self.assertEqual(sorted(expected), check_copies.copies(synced))

    def test_zip_uses_only_the_current_name(self):
        payload = BytesIO()
        check_copies.pack(check_copies.ORIGIN, payload)

        with ZipFile(payload) as archive:
            names = archive.namelist()
            self.assertTrue(all(name.startswith('docs-canon/') for name in names))
            self.assertIn('docs-canon/scripts/check_docs.py', names)
            self.assertIn(b'name: docs-canon\n', archive.read('docs-canon/SKILL.md').replace(b'\r\n', b'\n'))
            self.assertFalse(any('__pycache__' in name for name in names))


if __name__ == '__main__':
    unittest.main()
