"""Read-only audit of the completed rows of a PL3 v15 historical export.

Only the six-group prefix of table 03 is used. No ranking or forecasting code.
"""

import math
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from . import __version__
from .common import Snapshot, integer, iso_day, require, window_slices
from .stats import binomial_survival, brier, paired, wilson

MODES = ("命中优先", "奖金加权", "两类兼顾")
OLD = "旧版10组六"
GROUPS = ("组六", "组三")
LIMITS = {"组六": 120, "组三": 90}
BASE_FIELDS = ("期号", "日期", "百", "十", "个")
LEGACY_FIELDS = (
    *BASE_FIELDS,
    "档案截至",
    "开奖号",
    "组六前20注",
    "组六类内名次（0为形态不符）",
    *(f"组六{k}注命中" for k in (5, 10, 15, 20)),
)
EXTRA = (
    "组六组数",
    "组三组数",
    "组六名单",
    "组三名单",
    "公平概率",
    "合计分值",
    "成本",
    "奖金",
    "净额",
    "累计净额",
)
DETAIL_FIELDS = (
    *BASE_FIELDS,
    "依据截至",
    "开奖",
    "形态",
    "规范号码",
    "类内名次",
    "开出号码分值",
    "组六首位",
    "组六首位分值",
    "组三首位",
    "组三首位分值",
    OLD + "命中",
    *(mode + suffix for mode in MODES for suffix in EXTRA),
)
SCALE = 1_000_000_000


@dataclass(frozen=True)
class Draw:
    issue: str
    day: str
    digits: str
    previous: str

    @property
    def shape(self) -> str:
        return ("豹子", "组三", "组六")[len(set(self.digits)) - 1]

    @property
    def code(self) -> str:
        return "".join(sorted(self.digits))


@dataclass(frozen=True)
class Ledger:
    six: int
    three: int
    gross: int
    points: int | None

    @property
    def cost(self) -> int:
        return (self.six + self.three) * 2

    @property
    def net(self) -> int:
        return self.gross - self.cost

    @property
    def fair(self) -> float:
        return (6 * self.six + 3 * self.three) / 1000


def _sequence(source: Snapshot) -> list[Draw]:
    result: list[Draw] = []
    today = datetime.now(timezone.utc).date()
    for at, row in source.records(("期号", "日期", "开奖"), header=False):
        issue, day, digits = row["期号"], row["日期"], row["开奖"]
        require(
            re.fullmatch(r"[0-9]{7}", issue) is not None and 1 <= int(issue[4:]) <= 366, f"{at} 期号无效"
        )
        require(iso_day(day, at) <= today and issue[:4] == day[:4], f"{at} 年份或日期不符")
        require(re.fullmatch(r"[0-9]{3}", digits) is not None, f"{at} 开奖必须保留三位数字")
        previous = result[-1].issue if result else "无"
        if result:
            require(result[-1].day < day, f"{at} 日期重复或倒序")
            expected = (
                int(previous) + 1 if issue[:4] == previous[:4] else (int(previous[:4]) + 1) * 1000 + 1
            )
            require(int(issue) == expected, f"{at} 期号断档、重复或倒序")
        result.append(Draw(issue, day, digits, previous))
    return result


def _align(at: str, row: dict, ref: Draw, cutoff: str, result: str) -> None:
    require(row["期号"] == ref.issue and row["日期"] == ref.day, f"{at} 期号或日期未对齐")
    require(row[cutoff] == ref.previous, f"{at} {cutoff} 必须为上一期，存在时间错位")
    require(
        row[result] == ref.digits and [row[k] for k in ("百", "十", "个")] == list(ref.digits),
        f"{at} 开奖或分位不一致",
    )


def _codes(text: str, group: str, length: int, at: str) -> list[str]:
    codes = text.split()
    require(len(codes) == length and len(set(codes)) == length, f"{at} {group} 名单数量或去重失败")
    for code in codes:
        require(
            re.fullmatch("[0-9]{3}", code) is not None
            and code == "".join(sorted(code))
            and len(set(code)) == (3 if group == "组六" else 2),
            f"{at} {group} 名单含非规范号码",
        )
    return codes


def _rank(codes: list[str], rank: int, group: str, d: Draw, at: str) -> None:
    require((rank != 0) == (group == d.shape), f"{at} {group} 名次与形态不符")
    if 1 <= rank <= len(codes):
        require(codes[rank - 1] == d.code, f"{at} {group} 名次未对齐")
    else:
        require(d.code not in codes, f"{at} {group} 名次与名单冲突")


def _legacy(source: Snapshot, draws: list[Draw]) -> list[Ledger]:
    results = []
    for i, (at, row) in enumerate(source.records(LEGACY_FIELDS, extra=True)):
        require(i < len(draws), f"{at} 超出档案范围")
        d = draws[i]
        _align(at, row, d, "档案截至", "开奖号")
        codes = _codes(row["组六前20注"], "组六", 20, at)
        pos = integer(row["组六类内名次（0为形态不符）"], at + " 组六名次", 0, 120)
        _rank(codes, pos, "组六", d, at)
        for k in (5, 10, 15, 20):
            field = f"组六{k}注命中"
            require(row[field] == str(int(d.code in codes[:k])), f"{at} {field} 不符")
        results.append(Ledger(10, 0, 173 if d.code in codes[:10] else 0, None))
    require(len(results) == len(draws), "03 末尾缺失记录")
    return results


def _details(source: Snapshot, draws: list[Draw], legacy: list[Ledger]) -> dict[str, list[Ledger]]:
    results: dict[str, list[Ledger]] = {key: [] for key in MODES}
    totals = dict.fromkeys(MODES, 0)
    for i, (at, row) in enumerate(source.records(DETAIL_FIELDS, extra=True)):
        require(i < len(draws), f"{at} 超出档案范围")
        d = draws[i]
        _align(at, row, d, "依据截至", "开奖")
        require(row["形态"] == d.shape and row["规范号码"] == d.code, f"{at} 形态或规范号码错误")
        require(row[OLD + "命中"] == str(int(legacy[i].gross > 0)), f"{at} 旧版标记与 03 不符")
        pos = integer(row["类内名次"], at + " 类内名次", 0, LIMITS.get(d.shape, 0))
        points = integer(row["开出号码分值"], at + " 开出号码分值", 0, SCALE)
        longest = {}
        heads = {}
        for group in GROUPS:
            longest[group] = _codes(row[group + "首位"], group, 1, at)
            heads[group] = integer(row[group + "首位分值"], at + " " + group + "首位分值", 0, SCALE)
            if group == d.shape:
                _rank(longest[group], pos, group, d, at)
                require(
                    points <= heads[group] and (pos != 1 or points == heads[group]),
                    f"{at} 该号码分值与首位不符",
                )
        for mode in MODES:
            where = f"{at} {mode}"
            lists = {}
            for group in GROUPS:
                size = integer(row[mode + group + "组数"], where + " " + group + "组数", 0, 10)
                codes = _codes(row[mode + group + "名单"], group, size, where)
                prefix = longest[group]
                k = min(len(prefix), size)
                require(prefix[:k] == codes[:k], f"{where} {group} 前缀不一致")
                if size > len(prefix):
                    longest[group] = codes
                if group == d.shape:
                    _rank(codes, pos, group, d, where)
                lists[group] = codes
            six, three = lists["组六"], lists["组三"]
            require(len(six) + len(three) == 10, f"{where} 记录总组数与 v15 标准档不符")
            if mode == MODES[0]:
                require(len(six) == 10, f"{where} 无法与固定 10 组六对照")
            if mode == MODES[2]:
                require(six and three, f"{where} 分类不全")
            gross = 173 if d.code in six else 346 if d.code in three else 0
            min_points = sum(heads[g] for g in GROUPS if lists[g])
            max_points = sum(heads[g] * len(lists[g]) for g in GROUPS)
            score = integer(
                row[mode + "合计分值"], where + " 合计分值", min_points, min(SCALE, max_points)
            )
            entry = Ledger(len(six), len(three), gross, score)
            fair = row[mode + "公平概率"]
            require(
                re.fullmatch(r"0\.[0-9]{1,12}", fair) is not None
                and Decimal(fair) * 1000 == 6 * len(six) + 3 * len(three),
                f"{where} 公平概率有误",
            )
            totals[mode] += entry.net
            for field, value in (
                ("成本", entry.cost),
                ("奖金", entry.gross),
                ("净额", entry.net),
                ("累计净额", totals[mode]),
            ):
                require(row[mode + field] == str(value), f"{where} {field} 不符")
            results[mode].append(entry)
    require(len(results[MODES[0]]) == len(draws), "27 末尾缺失记录")
    results[OLD] = legacy
    return results


def _ledger_summary(entries: list[Ledger]) -> dict:
    n = len(entries)
    miss = longest = balance = peak = drawdown = 0
    for e in entries:
        miss = 0 if e.gross else miss + 1
        longest = max(longest, miss)
        balance += e.net
        peak = max(peak, balance)
        drawdown = max(drawdown, peak - balance)
    y = [int(e.gross > 0) for e in entries]
    points = [e.points / SCALE for e in entries if e.points is not None]
    fair = [e.fair for e in entries]
    return {
        "hits": sum(y),
        "hit6": sum(e.gross == 173 for e in entries),
        "hit3": sum(e.gross == 346 for e in entries),
        "rate": sum(y) / n,
        "only_six": sum(not e.three for e in entries),
        "only_three": sum(not e.six for e in entries),
        "mixed": sum(bool(e.six and e.three) for e in entries),
        "six": sum(e.six for e in entries),
        "three": sum(e.three for e in entries),
        "cost": sum(e.cost for e in entries),
        "gross": sum(e.gross for e in entries),
        "net": balance,
        "drawdown": drawdown,
        "longest_miss": longest,
        "trailing_miss": miss,
        "fair_mean": math.fsum(fair) / n,
        "score_mean": math.fsum(points) / n if points else None,
        "brier": brier(points, y) if points else None,
        "fair_brier": brier(fair, y),
    }


def _summarize(draws: list[Draw], records: dict[str, list[Ledger]]) -> dict:
    ledgers = {key: _ledger_summary(rows) for key, rows in records.items()}
    n = len(draws)
    new, old = ledgers[MODES[0]]["hits"], ledgers[OLD]["hits"]
    both = sum(bool(a.gross and b.gross) for a, b in zip(records[MODES[0]], records[OLD], strict=True))
    neither = n - new - old + both
    return {
        "n": n,
        "start": draws[0].day,
        "end": draws[-1].day,
        "first_issue": draws[0].issue,
        "last_issue": draws[-1].issue,
        "shapes": {key: sum(d.shape == key for d in draws) for key in (*GROUPS, "豹子")},
        "ledgers": ledgers,
        "both": both,
        "neither": neither,
        "paired": paired(new - both, old - both, both + neither),
        "wilson95": wilson(new, n),
        "p_fair_one_sided": binomial_survival(new, n, 0.06),
    }


def audit_v15(draws: str | Path, legacy: str | Path, detail: str | Path, *, warmup: int = 500) -> dict:
    """Analyze only historical, aligned CSVs. The three file paths are never stored."""
    sources = [
        Snapshot.read(Path(path), name)
        for path, name in ((draws, "draws"), (legacy, "03"), (detail, "27"))
    ]
    all_draws = _sequence(sources[0])
    require(type(warmup) is int and 0 <= warmup < len(all_draws), "预热期数无效或没有剩余记录")
    old = _legacy(sources[1], all_draws)[warmup:]
    active = all_draws[warmup:]
    records = _details(sources[2], active, old)
    windows = window_slices([int(d.issue[:4]) for d in active], periods=True)
    return {
        "schema": 1,
        "version": __version__,
        "kind": "v15",
        "sources": {s.label: s.digest() for s in sources},
        "warmup": warmup,
        "archive_size": len(all_draws),
        "windows": {
            key: _summarize(active[a:b], {m: rows[a:b] for m, rows in records.items()})
            for key, a, b in windows
        },
    }
