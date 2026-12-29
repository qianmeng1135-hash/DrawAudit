import csv
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from drawaudit import AuditError, audit_folder, audit_v15
from drawaudit.common import Snapshot
from drawaudit.v15 import _sequence

SOURCE = Path(__file__).resolve().parents[1] / "examples" / "v15"


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name) / "只读 测试"
        shutil.copytree(SOURCE, self.base)
        self.results = self.base / "回测结果"
        self.paths = {p: self.results / f"{p}_synthetic.csv" for p in ("03", "27", "28", "30")}
        self.raw = self.base / "src" / "draws.csv"

    def check(self):
        return audit_folder(self.base, warmup=2, cross_check=True)

    def edit(self, name, field, value, index=0):
        path = self.paths[name]
        with path.open(encoding="utf-8", newline="") as f:
            rows = list(csv.reader(f))
        rows[index + 1][rows[0].index(field)] = value
        with path.open("w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerows(rows)

    def reject(self, name, cases):
        original = self.paths[name].read_bytes()
        for field, value in cases:
            self.paths[name].write_bytes(original)
            self.edit(name, field, value)
            with self.subTest(name=name, field=field, value=value), self.assertRaises(AuditError):
                self.check()

    def test_hand_counted_fixture(self):
        result = self.check()
        self.assertEqual(result["archive_size"], 62)
        self.assertEqual(result["warmup"], 2)
        self.assertEqual(result["cross_check_rows"], {"28": 8, "30": 2})
        self.assertEqual(set(result["sources"]), {"draws", "03", "27", "28", "30"})
        w = result["windows"]["all"]
        self.assertEqual((w["n"], w["first_issue"], w["last_issue"]), (60, "1950003", "1950062"))
        self.assertEqual(w["shapes"], {"组六": 43, "组三": 15, "豹子": 2})
        self.assertEqual((w["both"], w["neither"]), (1, 53))
        self.assertEqual(w["paired"], {"wins": 3, "losses": 3, "ties": 54, "p_one_sided": 0.65625})
        new = w["ledgers"]["命中优先"]
        self.assertEqual((new["cost"], new["gross"], new["net"]), (1200, 4 * 173, -508))
        self.assertEqual(w["ledgers"]["两类兼顾"]["hit3"], 1)
        self.assertEqual(w["ledgers"]["两类兼顾"]["gross"], 4 * 173 + 346)
        self.assertIsNone(w["ledgers"]["旧版10组六"]["brier"])
        self.assertAlmostEqual(new["brier"], new["fair_brier"])
        self.assertEqual(result["windows"]["last_30"]["paired"]["p_one_sided"], 0.75)
        text = json.dumps(result, ensure_ascii=False)
        for private in ("012 013", "名单", "1950-01-04", "只读 测试", "1950004"):
            self.assertNotIn(private, text)

    def test_three_file_api_and_unverified_tables(self):
        a = audit_v15(self.raw, self.paths["03"], self.paths["27"], warmup=2)
        self.paths["28"].write_bytes(b"")
        b = audit_folder(self.base, warmup=2)
        self.assertEqual(a, b)
        self.assertNotIn("cross_check_rows", a)
        with self.assertRaises(AuditError):
            self.check()

    def test_no_matching_file_and_ambiguous_pattern(self):
        self.paths["03"].rename(self.results / "other.csv")
        with self.assertRaises(AuditError):
            self.check()
        for suffix in ("a", "b"):
            shutil.copyfile(self.results / "other.csv", self.results / f"03_{suffix}.csv")
        with self.assertRaises(AuditError):
            self.check()

    def test_wrong_warmup_and_missing_raw_rows(self):
        for size in (-1, True, 0, 1, 3, 62, 1000, 0.5):
            with self.subTest(size=size), self.assertRaises(AuditError):
                audit_folder(self.base, warmup=size)
        lines = self.raw.read_bytes().splitlines()
        self.raw.write_bytes(b"\n".join(lines[:-1]))
        with self.assertRaises(AuditError):
            self.check()

    def test_monotone_dates_and_year_transition(self):
        def parse(line):
            return _sequence(Snapshot("draws", ("2018365,2018-12-31,012\n" + line).encode()))

        self.assertEqual(parse("2019001,2019-01-04,020")[-1].previous, "2018365")
        for value in [
            "2019002,2019-01-02,012",
            "2020001,2020-01-01,000",
            "2019001,2019-01-01,20",
            "2018366,2018-12-31,001",
            "2019001,2020-01-01,300",
            "2019001,2019-02-29,898",
            "2019000,2019-01-01,989",
            "2019001,2019-01-01,９２４",
            "2019001,2019-01-01,01a",
            "2019001,2019-01-01,000,",
            "9999001,9999-01-01,777",
        ]:
            with self.subTest(value=value), self.assertRaises(AuditError):
                parse(value)

    def test_detects_removed_or_duplicated_rows(self):
        for name, path in self.paths.items():
            original = path.read_bytes()
            lines = original.splitlines()
            for changed in (
                lines[:-1],
                lines + [lines[-1]],
                lines[:1] + lines[2:],
                lines[:2] + lines[1:],
            ):
                path.write_bytes(b"\n".join(changed))
                with self.subTest(name=name), self.assertRaises(AuditError):
                    self.check()
            path.write_bytes(original)

    def test_stale_or_forged_legacy(self):
        self.reject(
            "03",
            [
                ("期号", "1950002"),
                ("日期", "1950-02-03"),
                ("档案截至", "1950001"),
                ("百", "1"),
                ("开奖号", "120"),
                ("组六前20注", "012"),
                ("组六类内名次（0为形态不符）", "2"),
                ("组六5注命中", "0"),
                ("组六10注命中", "0"),
                ("组六15注命中", "0"),
                ("组六20注命中", "0"),
            ],
        )

    def test_stale_or_forged_detail(self):
        self.reject(
            "27",
            [
                ("期号", "1950002"),
                ("日期", "1950-02-01"),
                ("依据截至", "1950003"),
                ("开奖", "012"),
                ("十", "2"),
                ("形态", "组三"),
                ("规范号码", "210"),
                ("类内名次", "0"),
                ("开出号码分值", "6000001"),
                ("组六首位分值", "5999999"),
                ("组三首位", "012"),
                ("旧版10组六命中", "0"),
                ("命中优先组六组数", "11"),
                ("命中优先组三组数", "-1"),
                ("命中优先合计分值", "99999999"),
                ("命中优先公平概率", "0.06e0"),
                ("命中优先公平概率", "0.06001"),
                ("命中优先成本", "21"),
                ("命中优先奖金", "0"),
                ("命中优先净额", "-20"),
                ("命中优先累计净额", "-20"),
                ("两类兼顾组三名单", "010"),
            ],
        )

    def test_duplicate_noncanonical_wrong_category_and_reordered_prefix(self):
        codes = "012 013 014 015 016 017 018 019 023 024"
        self.reject(
            "27",
            [
                ("命中优先组六名单", codes.replace("014", bad))
                for bad in ("012", "104", "001", "111", "01", "009", "09A", "００１", "<x>", "")
            ]
            + [("命中优先组六名单", codes.replace("013 014", "014 013"))],
        )

    def test_tampered_summary(self):
        self.reject(
            "28",
            [
                ("时段", "伪造"),
                ("方案", "第三方"),
                ("净额", "-507"),
                ("起始", "1950002"),
                ("历史命中率", "NaN%"),
                ("平均模型分值", "0.06"),
                ("公平Brier分数", "inf"),
                ("最长连空", "99"),
                ("命中Brier分数", "-"),
                ("净额除以成本", "0%"),
            ],
        )
        self.reject(
            "30",
            [
                ("时段", "缺失"),
                ("期数", "61"),
                ("新95%下限", "0%"),
                ("仅旧命中", "4"),
                ("均未中", "55"),
                ("新对公平单侧p", "0"),
                ("新对旧配对单侧p", "0.5"),
            ],
        )

    def test_ignore_unrelated_fields_but_not_duplicate_headers(self):
        raw = self.paths["03"].read_text(encoding="utf-8").splitlines()
        self.paths["03"].write_text("\n".join(x + ",extra" for x in raw), encoding="utf-8")
        self.assertEqual(self.check()["windows"]["all"]["n"], 60)
        self.paths["03"].write_text("\n".join(x + ",期号" for x in raw), encoding="utf-8")
        with self.assertRaises(AuditError):
            self.check()

    def test_detects_triple_credited_as_hit(self):
        self.edit("27", "命中优先奖金", "173", index=3)
        with self.assertRaisesRegex(AuditError, "奖金"):
            self.check()
