import socket
import unittest

from tests.cli.support import CliCase
from tests.support import HomeCase, call


class UiCommandTests(CliCase):
    def test_help(self):
        code, out, _ = self.dmem("ui", "--help")
        self.assertEqual(code, 0)
        for flag in ("--port", "--idle", "--no-open", "--format"):
            self.assertIn(flag, out)
        self.assertNotIn("--as-agent", out)

    def test_port_in_use(self):
        taken = socket.socket()
        taken.bind(("127.0.0.1", 0))
        taken.listen(1)
        try:
            code, out, err = self.dmem("ui", "--no-open", "--port", taken.getsockname()[1])
        finally:
            taken.close()
        self.assertEqual((code, out), (1, ""))
        self.assertIn("is in use", err)

    def test_idle_must_be_positive(self):
        code, _, _ = self.dmem("ui", "--no-open", "--idle", "0")
        self.assertEqual(code, 2)


class NoDataHomeTests(HomeCase):
    def test_refused_before_init(self):
        from dmem.cli import main as cli  # pylint: disable=import-outside-toplevel
        code, out, err = call(cli.main, "ui", "--no-open")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("dmem init", err)


if __name__ == "__main__":
    unittest.main()
