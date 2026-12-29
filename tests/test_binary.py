import csv
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from drawaudit import AuditError, audit_binary
from drawaudit.binary import FIELDS
from drawaudit.common import window_slices
from scripts.example_events import generate

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
EXAMPLE = EXAMPLES / "events.csv"
ROW = ["sample-1", "2024-01-01T12:00:00+08:00", "2024-01-01T05:00:00Z", "1", "0.8", "0.5"]
OTHER = ["sample-2", "2024-01-02T11:00:00+08:00", "2024-01-02T05:00:00Z", "0", "0.3", "0.5"]


class BinaryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.file = Path(temp.name) / "敏感 路径.csv"

    def write(self, *rows, fields=FIELDS):
        with self.file.open("w", encoding="utf-8-sig", newline="") as target:
            csv.writer(target).writerows([fields, *rows])
        return self.file

    def test_basic_known_answer_and_privacy(self):
        result = audit_binary(self.write(ROW, OTHER))
        self.assertEqual(result["sources"]["events"], hashlib.sha256(self.file.read_bytes()).hexdigest())
        w = result["windows"]["all"]
        self.assertEqual(w["positives"], 1)
        self.assertAlmostEqual(w["model"]["brier"], 0.065)
        self.assertEqual(w["baseline"]["brier"], 0.25)
        self.assertAlmostEqual(w["brier_gain"], 0.185)
        self.assertAlmostEqual(w["brier_skill"], 0.74)
        self.assertEqual(w["paired"], dict(wins=2, losses=0, ties=0, p_one_sided=0.25))
        raw = json.dumps(result, ensure_ascii=False, allow_nan=False)
        for forbidden in ("sample-1", self.file.name, "12:00:00", tempfile.gettempdir()):
            self.assertNotIn(forbidden, raw)

    def test_public_example_rebuild_and_results(self):
        stream = io.StringIO()
        generate(stream)
        self.assertEqual(stream.getvalue().encode(), EXAMPLE.read_bytes())
        r = audit_binary(EXAMPLE)
        self.assertEqual(list(r["windows"]), ["all", "last_365", "last_90", "last_30", "2023", "2024"])
        w = r["windows"]["all"]
        self.assertEqual((w["n"], w["positives"]), (400, 135))
        self.assertAlmostEqual(w["model"]["brier"], 0.130887560325)
        self.assertAlmostEqual(w["baseline"]["brier"], 0.145539797325)
        self.assertLess(r["windows"]["last_30"]["brier_gain"], 0)
        self.assertGreater(w["brier_gain"], 0)

    def test_utc_boundary_and_ties(self):
        row = ROW.copy()
        row[1:3] = ["2023-12-31T19:00:00Z", "2024-01-01T04:00:00.123+08:00"]
        next_row = row.copy()
        next_row[0] = "event2"
        r = audit_binary(self.write(row, next_row))
        self.assertEqual(r["windows"]["all"]["start"], "2023-12-31")
        self.assertEqual(r["windows"]["all"]["n"], 2)

    def test_perfect_baseline_and_impossible_event(self):
        row = ROW.copy()
        row[4:6] = ["0", "1"]
        w = audit_binary(self.write(row))["windows"]["all"]
        self.assertIsNone(w["brier_skill"])
        self.assertIsNone(w["model"]["log_loss"])
        self.assertEqual(w["paired"]["losses"], 1)
        row[4] = "1.00"
        w = audit_binary(self.write(row))["windows"]["all"]
        self.assertEqual(w["paired"]["ties"], 1)
        self.assertIsNone(w["paired"]["p_one_sided"])

    def test_reject_future_duplicate_and_reverse(self):
        for rows in [(ROW, ROW), (OTHER, ROW)]:
            with self.assertRaises(AuditError):
                audit_binary(self.write(*rows))
        cases = [
            (1, "2024-01-01T13:00:00+08:00"),
            (1, "2024-01-01T13:00:01+08:00"),
            (1, "2024-01-01T05:00:00"),
            (1, "2024-01-01T04:00:00-00:00"),
            (1, "2024-01-01T04:00:00+00:66"),
            (1, "0001-01-01T00:00:00+01:00"),
            (1, "2024-01-01T25:00:00Z"),
            (2, "9999-01-01T00:00:00Z"),
            (2, "2024-02-31T00:00:00Z"),
        ]
        for k, v in cases:
            with self.subTest(v=v), self.assertRaises(AuditError):
                row = ROW.copy()
                row[k] = v
                audit_binary(self.write(row))

    def test_reject_bad_field_values(self):
        for k, values in {
            0: ["", "a" * 81, "=A3", "<script>", "!"],
            3: ["", "-1", "0.0", "2", "１"],
            4: ["1.1", "-1", "nan", "NaN", "inf", "1e-1", "0.0000000000001", "0,9", " 0.4", "%"],
            5: ["-0.1", "1.0000000001", "２"],
        }.items():
            for value in values:
                row = ROW.copy()
                row[k] = value
                with self.subTest(k=k, value=value), self.assertRaises(AuditError):
                    audit_binary(self.write(row))

    def test_error_messages_hide_user_values(self):
        with self.assertRaises(AuditError) as err:
            audit_binary(self.write([*ROW[:-1], "very-private-data"]))
        self.assertNotIn("very-private", str(err.exception))
        self.assertNotIn(self.file.name, str(err.exception))

    def test_strict_csv_shape(self):
        for header in [(*FIELDS, "x"), (*FIELDS, "outcome"), FIELDS[:-1], (), (*FIELDS, "")]:
            with self.assertRaises(AuditError):
                audit_binary(self.write(ROW, fields=header))
        for rows in [(), (ROW[:5],), (ROW, []), ([*ROW, "x"],)]:
            with self.assertRaises(AuditError):
                audit_binary(self.write(*rows))
        for raw in [b"", b"\x00", b"\x81", b'"bad"', b'"missing end']:
            self.file.write_bytes(raw)
            with self.assertRaises(AuditError):
                audit_binary(self.file)

    def test_resource_guards(self):
        with patch("drawaudit.common.MAX_BYTES", 10), self.assertRaises(AuditError):
            audit_binary(self.write(ROW))
        with patch("drawaudit.common.MAX_ROWS", 1), self.assertRaises(AuditError):
            audit_binary(self.write(ROW, OTHER))
        with self.assertRaises(AuditError):
            audit_binary(self.file.parent)

    def test_window_boundaries(self):
        self.assertEqual(window_slices([2021] * 30), [("all", 0, 30)])
        self.assertEqual(window_slices([2019] * 31)[1], ("last_30", 1, 31))
        spans = window_slices([2020, 2021, 2024, 2025], periods=True)
        self.assertIn(("through_2020", 0, 1), spans)
        self.assertIn(("y2021_2024", 1, 3), spans)
        self.assertIn(("since_2025", 3, 4), spans)
        with self.assertRaises(AuditError):
            window_slices([])
