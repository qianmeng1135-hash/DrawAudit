import contextlib
import io
import unittest
from pathlib import Path
from unittest.mock import patch

import start


class StartTests(unittest.TestCase):
    def run_menu(self, inputs):
        with (
            patch("builtins.input", side_effect=inputs),
            patch("start.main", return_value=0) as cli,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            code = start.launch()
            return code, cli.call_args[0][0] if cli.called else None

    def test_examples(self):
        for key, expected in [("", "binary"), ("1", "binary"), ("2", "v15")]:
            code, args = self.run_menu([key])
            self.assertEqual(code, 0)
            self.assertEqual(args[0], expected)
            self.assertTrue(Path(args[1]).exists())
            self.assertIn("--open", args)

    def test_preserves_special_path_as_one_argument(self):
        target = str(Path("test & 检查 (1)").absolute())
        for option, command in [("3", "binary"), ("4", "v15"), ("5", "verify")]:
            code, args = self.run_menu([option, f'"{target}"'])
            self.assertEqual(code, 0)
            self.assertEqual(args[:2], [command, target])
            if command == "verify":
                self.assertNotIn("--open", args)
            elif command == "v15":
                self.assertIn("--cross-check", args)

    def test_cancel_or_bad_choice(self):
        self.assertEqual(self.run_menu(["q"]), (0, None))
        self.assertEqual(self.run_menu(["3", ""]), (0, None))
        self.assertEqual(self.run_menu(["x"]), (2, None))
        self.assertEqual(self.run_menu(EOFError()), (0, None))
