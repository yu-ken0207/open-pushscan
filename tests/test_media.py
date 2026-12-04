import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import helpers  # noqa: E402
from open_pushscan import media  # noqa: E402


def rules(name, data):
    return {r: d for r, d in media.inspect(name, data)[0]}


class Media(unittest.TestCase):
    def setUp(self):
        self.exif = helpers.tiff_exif()

    def check_photo(self, found):
        self.assertEqual(found.get('media-gps'), '25.04, 121.55')
        self.assertIn('Jane Doe', found.get('media-owner', ''))
        self.assertEqual(found.get('media-device'), 'Phone Maker Phone 9')

    def test_jpeg(self):
        self.check_photo(rules('a.jpg', helpers.jpeg(self.exif)))

    def test_png_exif_and_text(self):
        found, texts = media.inspect('a.png', helpers.png({'Author': 'Jane', 'parameters': 'a cat, /home/jdoe/m.ckpt'}, self.exif))  # open-pushscan: allow
        kinds = [r for r, _ in found]
        self.assertEqual(kinds.count('media-text'), 2)
        self.assertIn('media-gps', kinds)
        self.assertTrue(any('/home/jdoe/' in t for t in texts))  # open-pushscan: allow

    def test_webp_tiff_heic(self):
        self.check_photo(rules('a.webp', helpers.webp(self.exif)))
        self.check_photo(rules('a.tiff', self.exif))
        self.check_photo(rules('a.heic', helpers.heic(self.exif)))

    def test_documents(self):
        self.assertEqual(rules('a.docx', helpers.docx())['document-author'], 'Jane Doe, jdoe, Example Corp')
        self.assertEqual(rules('a.pdf', helpers.pdf())['document-author'], 'Author=Jane Doe')

    def test_clean_files(self):
        self.assertEqual(rules('a.jpg', helpers.jpeg()), {})
        self.assertEqual(rules('a.png', helpers.png()), {})
        self.assertEqual(rules('a.docx', helpers.docx('', '', '')), {})

    def test_broken_files_do_not_crash(self):
        for name in ('a.jpg', 'a.png', 'a.webp', 'a.pdf', 'a.docx', 'a.heic'):
            media.inspect(name, b'\xff\xd8\xff\xe1\x00\x10Exif\0\0II*\0\x08\x00\x00\x00\xff\xff')
            media.inspect(name, b'')


if __name__ == '__main__':
    unittest.main()
