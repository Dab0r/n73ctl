"""Symbian path parser tests (no phone required)."""

import unittest

from n73ctl.errors import PathError
from n73ctl.paths import RemotePath, parse, split_parent


class PathTests(unittest.TestCase):
    def test_volume_root(self):
        self.assertEqual(parse("C:"), RemotePath("C", ()))
        self.assertEqual(parse("c:/"), RemotePath("C", ()))
        self.assertEqual(str(parse("C:")), "C:")

    def test_backslashes_and_nested(self):
        self.assertEqual(parse(r"c:\Data\Images"), RemotePath("C", ("Data", "Images")))
        self.assertEqual(str(parse(r"c:\Data\Images")), "C:/Data/Images")

    def test_dot_and_dotdot(self):
        self.assertEqual(parse("C:/Data/../Others/./x.txt"),
                         RemotePath("C", ("Others", "x.txt")))
        self.assertEqual(parse("C:/../../Data"), RemotePath("C", ("Data",)))

    def test_server_root(self):
        self.assertEqual(parse("/"), RemotePath(None, ()))
        self.assertEqual(parse(""), RemotePath(None, ()))

    def test_relative_parts(self):
        self.assertEqual(parse("Data/Images"), RemotePath(None, ("Data", "Images")))

    def test_split_parent(self):
        parent, name = split_parent(parse("C:/Data/a.txt"))
        self.assertEqual(parent, RemotePath("C", ("Data",)))
        self.assertEqual(name, "a.txt")

    def test_split_parent_rejects_volume_root(self):
        with self.assertRaises(PathError):
            split_parent(parse("C:"))

    def test_nul_byte_rejected(self):
        with self.assertRaises(PathError):
            parse("C:/Data/a\x00b")


if __name__ == "__main__":
    unittest.main()
