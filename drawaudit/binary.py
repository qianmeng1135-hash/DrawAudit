"""Audit two archived probability forecasts for the same binary outcomes."""

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .common import AuditError, Snapshot, require, window_slices
from .stats import paired, probability_metrics, wilson

FIELDS = (
    "event_id",
    "forecast_at",
    "observed_at",
    "outcome",
    "model_probability",
    "baseline_probability",
)
TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{1,6})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)


@dataclass(frozen=True)
class Event:
    day: str
    outcome: int
    model: float
    baseline: float


def _timestamp(text: str, at: str) -> datetime:
    require(
        TIMESTAMP.fullmatch(text) is not None and not text.endswith("-00:00"),
        f"{at} 时间须含秒和明确时区，例如 2024-01-01T00:00:00Z",
    )
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc)
    except (ValueError, OverflowError) as error:
        raise AuditError(f"{at} 时间无效") from error


def _probability(text: str, at: str) -> float:
    require(
        re.fullmatch(r"(?:0(?:\.[0-9]{1,12})?|1(?:\.0{1,12})?)", text) is not None,
        f"{at} 需要 0 到 1 的十进制概率，最多 12 位小数",
    )
    return float(text)


def _read(source: Snapshot) -> list[Event]:
    previous = None
    now = datetime.now(timezone.utc)
    ids = set()
    events = []
    for at, row in source.records(FIELDS):
        event_id = row["event_id"]
        require(
            re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", event_id) is not None,
            f"{at} event_id 格式无效",
        )
        require(event_id not in ids, f"{at} event_id 重复")
        ids.add(event_id)
        issued = _timestamp(row["forecast_at"], at + " forecast_at")
        observed = _timestamp(row["observed_at"], at + " observed_at")
        require(issued < observed, f"{at} 预测记录时间必须早于结果时间")
        require(observed <= now, f"{at} 尚未到达结果时间")
        require(previous is None or observed >= previous, f"{at} 结果时间倒序")
        previous = observed
        require(row["outcome"] in ("0", "1"), f"{at} outcome 需要 0 或 1")
        events.append(
            Event(
                observed.date().isoformat(),
                int(row["outcome"]),
                _probability(row["model_probability"], at + " model_probability"),
                _probability(row["baseline_probability"], at + " baseline_probability"),
            )
        )
    require(len({e.day[:4] for e in events}) <= 200, "结果跨度超过 200 个不同年份")
    return events


def _summarize(events: list[Event]) -> dict:
    n = len(events)
    y = [e.outcome for e in events]
    m = probability_metrics([e.model for e in events], y)
    b = probability_metrics([e.baseline for e in events], y)
    # Within one binary event, squared error is monotone in distance to its outcome.
    # Compare probabilities directly to avoid an artificial tie due to squaring.
    wins = sum((e.model > e.baseline if e.outcome else e.model < e.baseline) for e in events)
    ties = sum(e.model == e.baseline for e in events)
    return {
        "start": events[0].day,
        "end": events[-1].day,
        "n": n,
        "positives": sum(y),
        "rate": sum(y) / n,
        "wilson95": wilson(sum(y), n),
        "model": m,
        "baseline": b,
        "brier_gain": b["brier"] - m["brier"],
        "brier_skill": 1 - m["brier"] / b["brier"] if b["brier"] else None,
        "paired": paired(wins, n - wins - ties, ties),
    }


def audit_binary(path: str | Path) -> dict:
    """Return JSON-compatible aggregates without event IDs or file names."""
    source = Snapshot.read(Path(path), "events")
    events = _read(source)
    windows = window_slices([int(e.day[:4]) for e in events])
    return {
        "schema": 1,
        "version": __version__,
        "kind": "binary",
        "sources": {"events": source.digest()},
        "windows": {key: _summarize(events[a:b]) for key, a, b in windows},
    }
