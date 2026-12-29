import base64
import contextlib
import hashlib
import io
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from drawaudit import AuditError, audit_binary, verify_report, write_report
from drawaudit.__main__ import main
from drawaudit.report import MANIFEST, OUTPUTS

ROOT = Path(__file__).resolve().parents[1]
EVENTS = ROOT / "examples" / "events.csv"
ARCHIVE = ROOT / "examples" / "v15"


class ReportTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.out = self.root / "测试 报告"
        self.report = audit_binary(EVENTS)

    def test_deterministic_and_valid_integrity_manifest(self):
        a = write_report(self.report, self.out)
        b = write_report(audit_binary(EVENTS), self.root / "other")
        self.assertEqual(set(p.name for p in a.iterdir()), {*OUTPUTS, MANIFEST})
        for name in (*OUTPUTS, MANIFEST):
            self.assertEqual((a / name).read_bytes(), (b / name).read_bytes())
        for row in (a / MANIFEST).read_text("ascii").splitlines():
            digest, name = row.split("  ")
            self.assertEqual(hashlib.sha256((a / name).read_bytes()).hexdigest(), digest)
        self.assertEqual(json.loads((a / "report.json").read_text("utf-8")), self.report)
        self.assertIsNone(verify_report(a))

    def test_finished_directory_is_never_overwritten(self):
        self.out.mkdir()
        target = self.out / "index.html"
        target.write_bytes(b"original")
        with self.assertRaises(AuditError):
            write_report(self.report, self.out)
        self.assertEqual(target.read_bytes(), b"original")
        with self.assertRaises(AuditError):
            verify_report(self.out)

    def test_changed_bytes_and_rehashed_html(self):
        out = write_report(self.report, self.out)
        page = out / "index.html"
        before = hashlib.sha256(page.read_bytes()).hexdigest()
        page.write_bytes(page.read_bytes() + b"x")
        with self.assertRaisesRegex(AuditError, "SHA-256"):
            verify_report(out)
        summary = out / MANIFEST
        summary.write_bytes(
            summary.read_bytes().replace(
                before.encode(), hashlib.sha256(page.read_bytes()).hexdigest().encode()
            )
        )
        with self.assertRaisesRegex(AuditError, "重建"):
            verify_report(out)

    def test_rehashed_invalid_json_or_wrong_version(self):
        target = write_report(self.report, self.out)
        for raw in (b"{", b"null", b'{"schema":1,"version":"future","kind":"binary"}', b"\xff"):
            with self.subTest(raw=raw):
                (target / "report.json").write_bytes(raw)
                manifest = "".join(
                    f"{hashlib.sha256((target / name).read_bytes()).hexdigest()}  {name}\n"
                    for name in OUTPUTS
                )
                (target / MANIFEST).write_bytes(manifest.encode())
                with self.assertRaises(AuditError):
                    verify_report(target)

    def test_older_directory_untouched_if_name_taken(self):
        with (
            patch("drawaudit.report.Path.mkdir", side_effect=FileExistsError()),
            self.assertRaisesRegex(AuditError, "重名"),
        ):
            write_report(self.report)

    def test_safe_payload_and_content_policy(self):
        self.report["test"] = "</script><p>unsafe</p>&"
        out = write_report(self.report, self.out)
        page = (out / "index.html").read_text("utf-8")
        self.assertNotIn(self.report["test"], page)
        self.assertEqual(page.count("</script>"), 2)
        self.assertIn("connect-src 'none'", page)
        self.assertNotIn("<script src=", page)
        script = re.search(r"<script>(.*?)</script>", page, re.S)[1]
        fingerprint = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        self.assertIn(f"script-src 'sha256-{fingerprint}'", page)
        payload = re.search(r'<script id="payload" type="application/json">(.*?)</script>', page, re.S)[
            1
        ]
        self.assertEqual(payload.encode(), (out / "report.json").read_bytes())
        self.assertEqual(json.loads(payload)["test"], self.report["test"])

    def test_new_default_directory_each_run(self):
        previous = Path.cwd()
        self.addCleanup(os.chdir, previous)
        os.chdir(self.root)
        first = write_report(self.report)
        second = write_report(self.report)
        self.assertNotEqual(first, second)
        self.assertEqual(first.parent, Path("reports"))
        verify_report(first)
        verify_report(second)

    def test_invalid_type_or_too_large(self):
        with self.assertRaises(AuditError):
            write_report({"kind": "unsupported"}, self.out)
        with patch("drawaudit.report.MAX_FILE", 3), self.assertRaises(AuditError):
            write_report(self.report, self.out)
        self.assertFalse(self.out.exists())

    def test_cli_success_and_verify(self):
        with contextlib.redirect_stdout(io.StringIO()) as console:
            self.assertEqual(main(["binary", str(EVENTS), "-o", str(self.out)]), 0)
            self.assertEqual(main(["verify", str(self.out)]), 0)
            self.assertEqual(
                main(
                    [
                        "v15",
                        str(ARCHIVE),
                        "--warmup",
                        "2",
                        "--cross-check",
                        "-o",
                        str(self.root / "case"),
                    ]
                ),
                0,
            )
        self.assertIn("Brier", console.getvalue())
        self.assertIn("SHA-256", console.getvalue())
        self.assertIn("28 表 8 行", console.getvalue())

    def test_cli_redirected_output_with_legacy_windows_encoding(self):
        # Isolated Python ignores PYTHONUTF8. Windows pipes can then use CP1252.
        archive = ["v15", str(ARCHIVE), "--warmup", "2", "--cross-check", "-o", str(self.out)]
        with (
            io.TextIOWrapper(io.BytesIO(), encoding="cp1252", write_through=True) as stdout,
            io.TextIOWrapper(io.BytesIO(), encoding="cp1252", write_through=True) as stderr,
            contextlib.redirect_stdout(stdout),
            contextlib.redirect_stderr(stderr),
        ):
            with patch("sys.argv", ["drawaudit", *archive]):
                self.assertEqual(main(), 0)
            with patch("sys.argv", ["drawaudit", "verify", str(self.out)]):
                self.assertEqual(main(), 0)
            with patch("sys.argv", ["drawaudit", "verify", str(self.root / "missing")]):
                self.assertEqual(main(), 2)
            result = stdout.buffer.getvalue().decode("utf-8")
            self.assertIn("已核对 60 条记录", result)
            self.assertIn("测试 报告", result)
            self.assertIn("通过 SHA-256", result)
            self.assertIn("核验失败", stderr.buffer.getvalue().decode("utf-8"))

    def test_cli_invalid_data_does_not_publish(self):
        with contextlib.redirect_stderr(io.StringIO()) as console:
            self.assertEqual(main(["binary", str(self.root / "missing"), "-o", str(self.out)]), 2)
            self.assertEqual(main(["v15", str(ARCHIVE), "-o", str(self.out)]), 2)
        self.assertNotIn("Traceback", console.getvalue())
        self.assertFalse(self.out.exists())

    def test_cli_open_is_explicit_and_local(self):
        with (
            patch("webbrowser.open", return_value=False) as browser,
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            self.assertEqual(main(["binary", str(EVENTS), "-o", str(self.out), "--open"]), 0)
            browser.assert_called_once_with((self.out / "index.html").resolve().as_uri())

    def test_read_errors_are_actionable(self):
        with (
            patch("drawaudit.__main__.audit_binary", side_effect=PermissionError()),
            contextlib.redirect_stderr(io.StringIO()) as console,
        ):
            self.assertEqual(main(["binary", str(EVENTS), "-o", str(self.out)]), 2)
        self.assertIn("PermissionError", console.getvalue())
        self.assertNotIn(str(EVENTS), console.getvalue())
