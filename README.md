# slo-budget

An **SLO error-budget toolkit**. Define your Service Level Objectives,
feed in good/total event counts, and it tells you how much error budget
is left, projects when you'll run out, and evaluates multi-window
burn-rate alerts the way the Google SRE Workbook prescribes.

Pure Python 3.10+. Zero runtime dependencies. Runs as a CLI, a library,
or a CI gate.

```
   SLOs + good/total counts
            │
     ┌──────┴───────┐
     │              │
  account          burn
  (budget left,   (multi-window
   projection)     burn-rate alerts)
     │              │
     └──────┬───────┘
       findings + verdict
      (markdown / json / CI gate)
```

## Why error budgets

An SLO of 99.9% doesn't mean "never fail." It means **0.1% of events are
allowed to fail** — and that 0.1% is a *budget* you're meant to spend.
Spending it on shipping features is the point. The discipline is:

- While budget remains → ship freely; that's what it's for.
- When budget runs low → slow down, raise the bar on risk.
- When budget is exhausted → freeze risky changes and fix reliability
  until it refills.

This turns "are we reliable enough?" from an argument into a number.
slo-budget computes that number, and — crucially — the *burn rate*, so
you can alert on "we're spending budget too fast right now" instead of
on raw error spikes that may not matter.

This is the SLO subsystem of the platform in
[ai-ops-design](https://github.com/anshikapundeel/ai-ops-design); a
burn-rate alert is exactly the kind of signal that hands off to
[incident-pilot](https://github.com/anshikapundeel/incident-pilot). It
shares the finding/evidence shape with the rest of the stack.

## Install

```sh
git clone https://github.com/anshikapundeel/slo-budget
cd slo-budget
pip install -e .
```

Requires Python 3.10+. No other dependencies.

## Quick start

```sh
# Error-budget accounting + projection over the SLO window:
slo-budget account --config examples/slos.json

# Multi-window burn-rate alerting:
slo-budget burn --config examples/burn.json

# One-off, no config file:
slo-budget calc --objective 0.999 --good 9985000 --total 9990000 \
  --window-days 28 --elapsed-days 14

# JSON for dashboards / CI:
slo-budget account --config examples/slos.json --format json

# CI gate: exit 1 if any finding at/above a severity
slo-budget burn --config examples/burn.json --fail-at high
```

Sample `burn` output:

```
## 1. Burn-rate alert for 'checkout-availability'
Severity: 🔴 CRITICAL   Rule: burnrate.alert
Summary. FAST-BURN burn-rate alert. Burn rate 15.0 over 1h and 15.0 over
0.083h, both above the 14.4 threshold. At this rate the 30-day budget is
exhausted in ~48 hours.
```

## The two commands

### `account` — how much budget is left?

Given an SLO and the good/total counts over its window, it computes:

- **budget consumed / remaining** as a percentage (consumed > 100% means
  the budget is blown),
- the same in **absolute bad-event counts** ("~1,240 error-requests of
  budget left this month" is easier to act on than a ratio),
- whether the SLO is currently **met**,
- and — if you pass `--elapsed-days` — a **linear projection** of when
  the budget will be exhausted at the current burn.

It emits findings: `budget.healthy`, `budget.low`, `budget.exhausted`,
and `budget.projection` (fires when you're on track to run out before
the window closes).

### `burn` — should this page someone right now?

Implements the Google SRE Workbook's **multi-window, multi-burn-rate**
alerting. Burn rate is how fast you're spending budget relative to the
rate that would exactly exhaust it over the window: burn rate 1 = on
track, burn rate 14.4 = you'll exhaust a 30-day budget in ~2 days.

It requires **both** a long and a short window to exceed the threshold:
the long window gives significance (not a one-minute blip), the short
window confirms it's *still happening* (so the alert clears fast once
fixed). The default tiers are the canonical ones:

| Tier | Burn rate | Long / short window | Severity |
|---|---|---|---|
| fast-burn | 14.4 | 1h / 5m | CRITICAL |
| medium-burn | 6 | 6h / 30m | HIGH |
| slow-burn | 3 | 24h / 2h | MEDIUM |
| creep | 1 | 72h / 6h | LOW |

See [docs/ERROR_BUDGETS.md](docs/ERROR_BUDGETS.md) for the full
explanation of the math and why two windows.

## Input format

`account` config:

```json
{
  "slos": [
    {
      "name": "checkout-availability",
      "objective": 0.999,
      "window_days": 28,
      "good": 9985000,
      "total": 9990000,
      "elapsed_days": 14
    }
  ]
}
```

`burn` config:

```json
{
  "slos": [
    {
      "name": "checkout-availability",
      "objective": 0.999,
      "window_days": 30,
      "long_window":  {"good": 9850, "total": 10000, "duration_hours": 1.0},
      "short_window": {"good": 985,  "total": 1000,  "duration_hours": 0.0833}
    }
  ]
}
```

`objective` is a fraction in (0, 1): **0.999, not 99.9**. (The tool
rejects 99.9 with a clear message — that mistake is common enough to
guard against.)

## Using it in CI

Run `account` against your metrics (exported from Prometheus, a data
warehouse, wherever your SLIs live) and gate on the budget:

```yaml
- name: SLO budget check
  run: |
    slo-budget account --config slos.json --fail-at high \
      --output slo-report.md
```

`--fail-at high` exits 1 if any SLO's budget is exhausted, which you can
wire to a deploy freeze — the error-budget policy, enforced
mechanically. Or run it on a schedule and post the report to a channel.

## What this is and isn't

**Is:** a correct, auditable implementation of error-budget accounting
and the SRE Workbook's burn-rate alerting, usable as a CLI, a library,
or a CI gate. The math is in plain Python you can read.

**Isn't:**

- A metrics source. You bring the good/total counts (from Prometheus,
  BigQuery, etc.); this does the SLO math on them.
- A time-series database or a long-term SLO tracker. It computes status
  from the counts you give it; it doesn't store history. (Pointing it at
  a metrics backend is the natural extension.)
- An alerting *delivery* system. It decides *whether* to alert and at
  what severity; wiring that to PagerDuty/Slack is your alert manager's
  job — or hand the finding to incident-pilot.

## Project layout

```
slo_budget/
  model.py      SLO, Measurement, BudgetStatus, BurnRateResult, Finding
  budget.py     error-budget accounting + exhaustion projection
  burnrate.py   multi-window burn-rate evaluation (SRE Workbook tiers)
  analyze.py    turn budget/burn results into findings
  loader.py     JSON config loading
  report.py     markdown + json renderers
  __main__.py   CLI: account, burn, calc

tests/          23 tests: budget math, burn rate, windows, end-to-end
examples/       account + burn configs
docs/           ERROR_BUDGETS.md, DESIGN.md
```

## Tests

```sh
pip install pytest
pytest -v        # 23 tests
```

CI runs on Python 3.10, 3.11, 3.12.

## Roadmap

- [x] Error-budget accounting (consumed/remaining, events, met)
- [x] Linear exhaustion projection
- [x] Multi-window multi-burn-rate alerting (SRE Workbook tiers)
- [x] account / burn / calc CLI, `--fail-at` gate, JSON output
- [ ] Prometheus adapter: compute good/total from a query directly
- [ ] Latency SLOs from histogram buckets (not just precomputed ratios)
- [ ] Rolling-window store so `account` can track burn over time
- [ ] Alertmanager rule generator (emit the recording/alerting rules)
- [ ] Hand burn-rate alerts to incident-pilot automatically

## License

MIT.
