import argparse
import os
import tempfile
import unittest
import unittest.mock
from pathlib import Path, PurePosixPath, PureWindowsPath

from dmem import base, common, config
from tests.support import HomeCase, call


def _fails(kind: type[Exception]):
    def handler(args: argparse.Namespace) -> None:
        del args
        raise kind("bad thing at " + str(Path.home() / "x"))
    return handler


class RunTests(unittest.TestCase):
    def run_handler(self, handler):
        return call(lambda argv: common.run(handler, argparse.Namespace()))

    def test_success_is_zero(self):
        self.assertEqual(self.run_handler(lambda args: None)[0], 0)

    def test_tool_error_is_one_line_status_one_home_hidden(self):
        code, out, err = self.run_handler(_fails(common.ToolError))
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err, "bad thing at ~/x\n")

    def test_usage_error_is_status_two(self):
        self.assertEqual(self.run_handler(_fails(common.UsageError))[0], 2)

    def test_unexpected_error_has_no_traceback(self):
        code, _, err = self.run_handler(_fails(RuntimeError))
        self.assertEqual(code, 1)
        self.assertIn("error: RuntimeError: bad thing at ~/x", err)
        self.assertNotIn("Traceback", err)


class HideHomeTests(unittest.TestCase):
    def test_home_becomes_tilde_only_at_folder_boundaries(self):
        home = PurePosixPath("/srv/someone")
        self.assertEqual(base.hide_home("/srv/someone/a and /srv/someone10/b", home, windows=False),
                         "~/a and /srv/someone10/b")

    def test_windows_forms(self):
        home = PureWindowsPath("C:\\Users\\someone")
        text = "c:\\" + "users\\someone\\x and /c/" + "Users/someone/y"
        self.assertEqual(base.hide_home(text, home, windows=True),
                         "%USERPROFILE%\\x and %USERPROFILE%/y")

    def test_home_reached_through_a_link_is_hidden_too(self):
        with tempfile.TemporaryDirectory() as folder:
            real = Path(folder).resolve() / "real-home"
            real.mkdir()
            link = Path(folder) / "linked-home"
            link.symlink_to(real)
            with unittest.mock.patch.object(Path, "home", return_value=link):
                self.assertEqual(base.hide_home(f"{real}/a {link}/b"), "~/a ~/b")

    def test_user_path_expands_tilde(self):
        self.assertEqual(base.user_path("~/x"), Path.home() / "x")


class HomeFolderTests(HomeCase):
    def test_dmem_home_decides_every_path(self):
        self.assertEqual(base.home(), self.home)
        self.assertEqual(base.registry_path(), self.home / "registry.sqlite")
        self.assertEqual(base.project_store_path("P-1"), self.home / "projects" / "P-1" / "store.sqlite")
        self.assertEqual(base.commons_path(), self.home / "commons" / "store.sqlite")

    def test_default_home_without_the_variable(self):
        os.environ.pop("DMEM_HOME")
        self.assertEqual(base.home(), Path.home() / ".dmem")


class ConfigTests(HomeCase):
    def test_defaults_without_a_file(self):
        self.assertEqual(config.load(), config.DEFAULTS)

    def test_written_default_reads_back_and_is_not_overwritten(self):
        self.assertTrue(config.write_default())
        self.assertFalse(config.write_default())
        self.assertEqual(config.load(), config.DEFAULTS)

    def test_file_values_override_known_keys_only(self):
        base.config_path().write_text('{"ranking": {"text": 2, "bogus": 9}, "embedder": "fastembed", "x": 1}',
                                      encoding="utf-8")
        loaded = config.load()
        self.assertEqual(loaded["ranking"]["text"], 2.0)
        self.assertNotIn("bogus", loaded["ranking"])
        self.assertEqual(set(loaded), set(config.DEFAULTS))

    def test_bad_values_fall_back_to_defaults(self):
        base.config_path().write_text('{"ranking": {"text": "high"}, "backups_keep": 0}', encoding="utf-8")
        loaded = config.load()
        self.assertEqual((loaded["ranking"]["text"], loaded["backups_keep"]), (1.0, 10))

    def test_unreadable_file_means_defaults(self):
        base.config_path().write_text("{not json", encoding="utf-8")
        self.assertEqual(config.load(), config.DEFAULTS)


if __name__ == "__main__":
    unittest.main()
