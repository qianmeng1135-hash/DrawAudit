# DrawAudit

A small offline evaluator for **paired, archived binary probability forecasts**. It checks timestamp order, unique event IDs, binary outcomes and probability bounds before scoring. It generates a self-contained Chinese-language HTML report and machine-readable JSON. Python 3.10 or newer is sufficient. The runtime and unit tests only use the standard library.

## Try the synthetic monitor data

Run from the extracted source directory. Substitute `py -3 -X utf8` for `python` on Windows if needed.

```sh
python -m drawaudit binary examples/events.csv --out reports/demo
python -m drawaudit verify reports/demo
python -m unittest discover -s tests -v
```

Open `reports/demo/index.html` locally. The selector switches between the entire sample, trailing windows and calendar years. The JSON contains every window. Choose a new output directory on each run or omit `--out` to get a unique one.

The sample contains 400 synthetic monitor events. The model has a lower Brier score over all 400 events, but a higher one over the last 30. Select the primary evaluation window before examining outcomes. Running `python scripts/example_events.py` prints the deterministic sample.

## Bring your own data

```csv
event_id,forecast_at,observed_at,outcome,model_probability,baseline_probability
unit-01,2024-01-01T00:00:00Z,2024-01-01T12:00:00Z,1,0.8,0.5
unit-02,2024-01-02T00:00:00Z,2024-01-02T12:00:00Z,0,0.3,0.5
```

Use UTF-8 and the six headers above. Each row must describe the same outcome for both forecasts. Use the later of their two freeze times as `forecast_at`. Both timestamps require an explicit offset. Keep rows in non-decreasing order of outcome time. IDs must be unique and probabilities must be decimals between zero and one, with at most 12 fractional digits. Future observations and malformed records are rejected.

```python
from drawaudit import audit_binary

w = audit_binary("examples/events.csv")["windows"]["all"]
print(w["model"]["brier"], w["baseline"]["brier"], w["brier_gain"])
print(w["paired"])
```

A positive Brier gain means lower mean squared error for the model. The paired one-sided sign test counts wins among non-ties, ignoring the magnitude of the error difference. It relies on independent, exchangeable signs under the null. Binary log loss uses natural logs. An impossible outcome produces `log_loss: null` and a positive `impossible` count. Do not interpret a post-selected window as confirmatory evidence.

## Historical archive adapter

The project originated in a retrospective audit of Chinese PL3 lottery backtest exports. The optional adapter checks completed rows and ledger arithmetic, with no generator for future selections and no transactions. Reproduce the format checks with fictional data using `python -m drawaudit v15 examples/v15 --warmup 2 --cross-check`. Third-party archives are excluded. A [separate case note](history-case.md) records a 7,322-row audit in which the two records differed by one hit and the one-sided paired p-value was 0.50.

The report contains aggregate statistics, dates and source digests. Aggregates may be identifying. Review before sharing. Digest checks detect changes and do not authenticate origin or prove a prior commitment. See [security guidance](../SECURITY.md) and the [MIT license](../LICENSE).
