"""Print the public synthetic monitor log. No real equipment or user data."""

import csv
import random
import sys
from datetime import datetime, timedelta, timezone


def generate(stream):
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(
        [
            "event_id",
            "forecast_at",
            "observed_at",
            "outcome",
            "model_probability",
            "baseline_probability",
        ]
    )
    rng = random.Random(87201)
    start = datetime(2023, 10, 1, 8, tzinfo=timezone.utc)
    for i in range(400):
        issued = start + timedelta(days=i)
        observed = issued + timedelta(hours=12)
        # Simulated monitor risk, two noisy measurements and a subsequent label.
        risk = 0.02 + 0.96 * rng.random() ** 2
        baseline = 0.1 + 0.7 * risk + 0.26 * (rng.random() - 0.5)
        model = risk + 0.18 * (rng.random() - 0.5)
        if i % 23 == 0:
            model = baseline
        outcome = int(rng.random() < risk)
        writer.writerow(
            [
                f"MON-{i + 1:04d}",
                issued.isoformat(),
                observed.isoformat(),
                outcome,
                f"{max(0.01, min(0.99, model)):.4f}",
                f"{max(0.01, min(0.99, baseline)):.4f}",
            ]
        )


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", newline="")
    generate(sys.stdout)
