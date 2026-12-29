"""Read a bounded CSV snapshot once, hash those same bytes, and fail closed."""

import csv
import hashlib
import io
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

MAX_BYTES = 32 * 1024 * 1024
MAX_ROWS = 100_000
MAX_COLUMNS = 96


class AuditError(ValueError):
    """An input or output cannot be used for an audit."""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AuditError(message)


@dataclass(frozen=True)
class Snapshot:
    label: str
    data: bytes

    @classmethod
    def read(cls, path: Path, label: str) -> "Snapshot":
        require(path.is_file(), f"{label} 找不到普通文件")
        with path.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        require(len(raw) <= MAX_BYTES, f"{label} 超过 32 MiB 限制")
        require(b"\x00" not in raw, f"{label} 包含空字符，请另存为 UTF-8 CSV")
        return cls(label, raw)

    def digest(self) -> str:
        return hashlib.sha256(self.data).hexdigest()

    def records(
        self, fields: Sequence[str], *, header: bool = True, extra: bool = False
    ) -> Iterator[tuple[str, dict[str, str]]]:
        """Use logical CSV records. Never echo input values into error messages."""
        try:
            text = self.data.decode("utf-8-sig", errors="strict")
        except UnicodeDecodeError as error:
            raise AuditError(f"{self.label} 需要 UTF-8 编码") from error
        rows = csv.reader(io.StringIO(text, newline=""), strict=True)
        try:
            names = next(rows, []) if header else list(fields)
            require(0 < len(names) <= MAX_COLUMNS, f"{self.label} 表头无效或过宽")
            require(len(names) == len(set(names)) and "" not in names, f"{self.label} 列名重复或为空")
            missing = [key for key in fields if key not in names]
            require(not missing, f"{self.label} 缺少字段 " + "、".join(missing))
            require(extra or len(names) == len(fields), f"{self.label} 出现额外字段")
            count = 0
            for count, row in enumerate(rows, 1):
                at = f"{self.label} 第 {count} 条"
                require(count <= MAX_ROWS, f"{self.label} 超过 {MAX_ROWS} 条上限")
                require(len(row) == len(names), f"{at} 列数不一致")
                yield at, dict(zip(names, row, strict=True))
            require(count > 0, f"{self.label} 没有数据行")
        except csv.Error as error:
            raise AuditError(f"{self.label} 第 {rows.line_num} 行 CSV 格式错误") from error


def iso_day(text: str, at: str) -> date:
    try:
        day = date.fromisoformat(text)
    except ValueError as error:
        raise AuditError(f"{at} 日期无效") from error
    require(day.isoformat() == text, f"{at} 日期应为 YYYY-MM-DD")
    return day


def integer(text: str, at: str, low: int, high: int) -> int:
    require(re.fullmatch(r"(?:0|-?[1-9][0-9]{0,11})", text) is not None, f"{at} 需要整数")
    number = int(text)
    require(low <= number <= high, f"{at} 整数超出范围")
    return number


def window_slices(years: list[int], *, periods: bool = False) -> list[tuple[str, int, int]]:
    """Half-open ranges. Years must already be chronological."""
    n = len(years)
    require(n > 0, "没有可审计记录")
    result = [("all", 0, n)]
    for size in (365, 90, 30):
        if n > size:
            result.append((f"last_{size}", n - size, n))
    edges: list[tuple[int, int]] = []
    for i, year in enumerate(years):
        if i == 0 or year != years[i - 1]:
            edges.append((year, i))
    if periods:
        for label, a, b in (
            ("through_2020", 0, 2020),
            ("y2021_2024", 2021, 2024),
            ("since_2025", 2025, 9999),
        ):
            lo = next((i for y, i in edges if y >= a), n)
            hi = next((i for y, i in edges if y > b), n)
            if lo < hi and hi - lo < n:
                result.append((label, lo, hi))
    if len(edges) > 1:
        for i, (year, start) in enumerate(edges):
            end = edges[i + 1][1] if i + 1 < len(edges) else n
            result.append((str(year), start, end))
    return result
