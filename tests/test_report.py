import io
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src'))

from open_pushscan.report import _width, fit, wrap_line  # noqa: E402


class Wrap(unittest.TestCase):
    def test_short_line_is_left_alone(self):
        self.assertEqual(wrap_line('   Fix: Use a relative path', 60), ['   Fix: Use a relative path'])

    def test_english_breaks_between_words_under_the_label(self):
        line = ('   Why: This is an address inside a home or company network (including Tailscale 100.x). '
                'It shows how your network is laid out')
        rows = wrap_line(line, 60)
        self.assertGreater(len(rows), 1)
        self.assertTrue(all(_width(r) <= 60 for r in rows))
        self.assertTrue(all(r.startswith('        ') and not r.startswith('         ') for r in rows[1:]))
        self.assertEqual(' '.join(r.strip() for r in rows), ' '.join(line.split()))

    def test_chinese_breaks_by_width_and_keeps_punctuation_off_the_line_start(self):
        line = '   為什麼：這是從你電腦上找到的名稱或位址（主機名稱、帳號、內網位址等），公開出去別人就知道你用哪台電腦、在哪個網路'
        for cols in range(40, 80):
            rows = wrap_line(line, cols)
            self.assertTrue(all(_width(r) <= cols for r in rows), cols)
            self.assertTrue(all(r.strip()[0] not in '，。、）' for r in rows[1:]), cols)
            self.assertTrue(all(r[-1] != '（' for r in rows), cols)
            self.assertEqual(''.join(r.strip() for r in rows), line.strip(), cols)
            self.assertTrue(all(r.startswith(' ' * 11) for r in rows[1:]), cols)

    def test_a_word_longer_than_the_line_is_not_cut(self):
        url = 'https://example.com/' + 'a' * 80
        self.assertIn('   ' + url, wrap_line('   ' + url + ' end', 50))

    def test_not_a_terminal_is_left_alone(self):
        text = 'x ' * 200
        self.assertEqual(fit(text, io.StringIO()), text)


if __name__ == '__main__':
    unittest.main()
