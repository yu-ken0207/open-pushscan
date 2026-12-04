import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src'))

from open_pushscan.gitscan import Change, parse_patch  # noqa: E402

PATCH = '''diff --git a/a.txt b/a.txt
index 1..2 100644
--- a/a.txt
+++ b/a.txt
@@ -2 +2,3 @@
-old
+new line
+++ plus plus
+++++ five
diff --git a/gone.txt b/gone.txt
deleted file mode 100644
index 1..0
--- a/gone.txt
+++ /dev/null
@@ -1 +0,0 @@
-x
diff --git a/img.png b/img.png
new file mode 100644
index 0..1
Binary files /dev/null and b/img.png differ
diff --git a/dir with space/f.md b/dir with space/f.md
new file mode 100644
index 0..1
--- /dev/null
+++ b/dir with space/f.md\t
@@ -0,0 +1 @@
+hello
diff --git "a/we\\"ird.txt" "b/we\\"ird.txt"
new file mode 100644
--- /dev/null
+++ "b/we\\"ird.txt"
@@ -0,0 +1 @@
+q
diff --git a/run.sh b/run.sh
old mode 100644
new mode 100755
'''


class Patch(unittest.TestCase):
    def test_parse(self):
        c = Change()
        parse_patch(PATCH, c)
        self.assertEqual(c.files, {'a.txt': 'M', 'gone.txt': 'D', 'img.png': 'A', 'dir with space/f.md': 'A',
                                   'we"ird.txt': 'A', 'run.sh': 'M'})
        self.assertEqual(c.binary, {'img.png'})
        self.assertEqual(c.lines, [('a.txt', 2, 'new line'), ('a.txt', 3, '++ plus plus'), ('a.txt', 4, '++++ five'),
                                   ('dir with space/f.md', 1, 'hello'), ('we"ird.txt', 1, 'q')])


if __name__ == '__main__':
    unittest.main()
