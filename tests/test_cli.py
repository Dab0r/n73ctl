"""CLI guard checks that do not require a phone."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from n73ctl import cli
from n73ctl.errors import LocalFileError, PathError, Unsupported
from n73ctl.paths import parse


class RemoteNameTests(unittest.TestCase):
    def test_accepts_plain_name(self):
        self.assertEqual(cli._validate_remote_name("photo.jpg"), "photo.jpg")
        self.assertEqual(cli._validate_remote_name("app.sis"), "app.sis")

    def test_rejects_path_separators(self):
        for name in ("../x", "a/b", r"a\b", "", ".", "..", "a\x00b"):
            with self.subTest(name=name):
                with self.assertRaises(PathError):
                    cli._validate_remote_name(name)


class GuardTests(unittest.TestCase):
    def test_write_guard_blocks_protected_c_dirs(self):
        for path in ("C:/sys/x.exe", "c:/Private/a", "C:/resource/b"):
            with self.subTest(path=path):
                with self.assertRaises(Unsupported):
                    cli._guard_write(parse(path))

    def test_write_guard_allows_user_dirs(self):
        cli._guard_write(parse("C:/Data/x.txt"))
        cli._guard_write(parse("E:/sys/x.txt"))  # the guard applies to C: only

    def test_delete_guard_blocks_root_and_system(self):
        with self.assertRaises(Unsupported):
            cli._guard_delete(parse("C:"))
        with self.assertRaises(Unsupported):
            cli._guard_delete(parse("C:/sys/x.exe"))
        cli._guard_delete(parse("C:/Data/x.txt"))


class NoDeviceTests(unittest.TestCase):
    def test_get_refuses_directory_before_usb(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = SimpleNamespace(remote="C:/Data/file.txt", local=tmp, force=False)
            with self.assertRaises(LocalFileError):
                cli.cmd_get(args)

    def test_put_rejects_bad_name_before_usb(self):
        with tempfile.NamedTemporaryFile(suffix=".txt") as local:
            args = SimpleNamespace(local=local.name, remote_dir="C:/Data",
                                   name="../escape.txt")
            with self.assertRaises(PathError):
                cli.cmd_put(args)

    def test_install_rejects_bad_name_before_usb(self):
        with tempfile.NamedTemporaryFile(suffix=".sis") as local:
            args = SimpleNamespace(file=local.name, dir="C:/Data/Installs",
                                   name="a/b.sis")
            with self.assertRaises(PathError):
                cli.cmd_install(args)

    def test_bad_log_file_returns_78(self):
        with tempfile.TemporaryDirectory() as tmp:
            log_file = Path(tmp) / "missing" / "n73.log"
            self.assertEqual(cli.main(["--log-file", str(log_file), "ls"]), 78)


if __name__ == "__main__":
    unittest.main()
