"""Cross-check independent recomputations against selected v15 summary fields."""

import math
from pathlib import Path

from .common import AuditError, Snapshot, require
from .v15 import MODES, OLD, audit_v15

LABELS = {
    "all": "预热后",
    "through_2020": "至2020年",
    "y2021_2024": "2021–2024年",
    "since_2025": "2025年起",
    "last_365": "最近365期",
    "last_90": "最近90期",
    "last_30": "最近30期",
}
COUNTS = {
    "纯六期数": "only_six",
    "纯三期数": "only_three",
    "混合期数": "mixed",
    "累计组六组数": "six",
    "累计组三组数": "three",
    "中组六": "hit6",
    "中组三": "hit3",
    "命中期数": "hits",
    "成本": "cost",
    "奖金": "gross",
    "净额": "net",
    "最大回撤": "drawdown",
    "最长连空": "longest_miss",
    "末尾连空": "trailing_miss",
}
FIELDS28 = (
    "时段",
    "方案",
    "起始",
    "结束",
    "样本期数",
    "参与期数",
    *COUNTS,
    "历史命中率",
    "平均理论命中率",
    "净额除以成本",
    "平均模型分值",
    "命中Brier分数",
    "公平Brier分数",
)
FIELDS30 = (
    "时段",
    "期数",
    "新命中",
    "旧命中",
    "同时命中",
    "仅新命中",
    "仅旧命中",
    "均未中",
    "多命中",
    "新95%下限",
    "新95%上限",
    "新对公平单侧p",
    "新对旧配对单侧p",
    "新净额",
    "旧净额",
)


def _match(at: str, row: dict, expected: dict, percentages: tuple[str, ...]) -> None:
    for field, value in expected.items():
        raw = row[field]
        msg = f"{at} {field} 与重算结果不符"
        if value is None:
            require(raw == "", msg)
        elif isinstance(value, float):
            percent = field in percentages
            if percent:
                require(raw.endswith("%"), msg)
            try:
                actual = float(raw[:-1]) / 100 if percent else float(raw)
            except ValueError as error:
                raise AuditError(msg) from error
            tolerance = 5.01e-9 if percent else 1e-10
            require(math.isfinite(actual) and abs(actual - value) <= tolerance, msg)
        else:
            require(raw == str(value), msg)


def _check28(source: Snapshot, windows: dict) -> int:
    remaining = {(label, mode) for label in windows for mode in (*MODES, OLD)}
    count = len(remaining)
    for at, row in source.records(FIELDS28, extra=True):
        mode = row["方案"]
        if mode not in (*MODES, OLD):
            continue
        key = (row["时段"], mode)
        require(key in remaining, f"{at} 时段或方案重复或多余")
        remaining.remove(key)
        window = windows[row["时段"]]
        ledger = window["ledgers"][mode]
        expected = {name: ledger[k] for name, k in COUNTS.items()}
        expected.update(
            {
                "起始": window["first_issue"],
                "结束": window["last_issue"],
                "样本期数": window["n"],
                "参与期数": window["n"],
                "历史命中率": ledger["rate"],
                "平均理论命中率": ledger["fair_mean"],
                "净额除以成本": ledger["net"] / ledger["cost"],
                "平均模型分值": ledger["score_mean"],
                "命中Brier分数": ledger["brier"],
                "公平Brier分数": ledger["fair_brier"] if mode != OLD else None,
            }
        )
        _match(at, row, expected, ("历史命中率", "平均理论命中率", "净额除以成本", "平均模型分值"))
    require(not remaining, "28 缺少必要的时段或方案")
    return count


def _check30(source: Snapshot, windows: dict) -> int:
    remaining = set(windows)
    for at, row in source.records(FIELDS30, extra=True):
        key = row["时段"]
        require(key in remaining, f"{at} 时段重复或多余")
        remaining.remove(key)
        w = windows[key]
        new = w["ledgers"][MODES[0]]
        old = w["ledgers"][OLD]
        expected = {
            "期数": w["n"],
            "新命中": new["hits"],
            "旧命中": old["hits"],
            "同时命中": w["both"],
            "仅新命中": w["paired"]["wins"],
            "仅旧命中": w["paired"]["losses"],
            "均未中": w["neither"],
            "多命中": new["hits"] - old["hits"],
            "新95%下限": w["wilson95"][0],
            "新95%上限": w["wilson95"][1],
            "新对公平单侧p": w["p_fair_one_sided"],
            "新对旧配对单侧p": w["paired"]["p_one_sided"],
            "新净额": new["net"],
            "旧净额": old["net"],
        }
        _match(at, row, expected, ("新95%下限", "新95%上限"))
    require(not remaining, "30 缺少必要时段")
    return len(windows)


def _find(folder: Path, prefix: str) -> Path:
    matches = [p for p in folder.glob(f"{prefix}_*.csv") if p.is_file()]
    require(len(matches) == 1, f"回测结果目录中需要且仅允许一个 {prefix}_*.csv")
    return matches[0]


def audit_folder(folder: str | Path, *, warmup: int = 500, cross_check: bool = False) -> dict:
    """Resolve v15's documented directory layout without scanning unrelated files."""
    root = Path(folder)
    data = root / "回测结果"
    report = audit_v15(root / "src" / "draws.csv", _find(data, "03"), _find(data, "27"), warmup=warmup)
    if cross_check:
        windows = {LABELS.get(k, k + "年"): w for k, w in report["windows"].items()}
        checked = {}
        for prefix, check in (("28", _check28), ("30", _check30)):
            snapshot = Snapshot.read(_find(data, prefix), prefix)
            checked[prefix] = check(snapshot, windows)
            report["sources"][prefix] = snapshot.digest()
        report["cross_check_rows"] = checked
    return report
