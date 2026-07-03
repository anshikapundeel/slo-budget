# Design

How slo-budget is built and where it sits in the platform from
[ai-ops-design](https://github.com/anshikapundeel/ai-ops-design).

## Where it fits

slo-budget is the SLO subsystem. It answers two questions the rest of
the platform doesn't:

- **Strategically:** how much error budget does each service have, and
  what does that imply for shipping risk? (the `account` command)
- **Operationally:** is budget being spent fast enough right now to page
  someone? (the `burn` command)

A burn-rate alert is exactly the kind of signal that flows into
[incident-pilot](https://github.com/anshikapundeel/incident-pilot) — a
fast-burn finding *is* an incident. And it shares the finding/evidence
shape with every other tool in the stack, so its output is
interchangeable.

It completes the platform's coverage:

| Tool | Question |
|---|---|
| perf-advisor | what's wrong with this run? |
| regression-radar | is this run worse than the baseline? |
| llm-perf-probe | how does the model serve under load? |
| deploy-risk | how risky is this change to ship? |
| incident-pilot | what's going on with this alert? |
| **slo-budget** | **are we reliable enough, and is the budget burning?** |

## Module structure

The math is deliberately separated from the policy:

- `budget.py` — pure error-budget arithmetic. Given an SLO and counts,
  compute consumed/remaining/projection. No notion of severity or
  findings; just numbers.
- `burnrate.py` — pure burn-rate evaluation. Given an SLO and two window
  measurements, decide which tier (if any) fires. Again just the
  mechanism.
- `analyze.py` — the policy layer. Turns the numbers from the two
  modules above into findings with severities and SRE-standard
  suggestions ("freeze risky changes," "page now").

This split means the math is independently testable (and heavily
tested — `test_slo.py` checks it against hand-computed cases) and the
policy can change without touching the arithmetic.

## Why the math is in plain Python

Error-budget math is simple enough that hiding it behind a dependency
would be silly, and a tool that makes go/no-go reliability calls should
be one you can audit by reading. The whole of `budget.py` and
`burnrate.py` is a page each. Zero dependencies, fully readable.

## Design decisions worth noting

**Objective is a fraction, and we reject the percentage mistake.**
`objective=0.999`, not `99.9`. Passing 99.9 is such a common error that
the SLO constructor rejects it with a message explaining the fix, rather
than silently computing nonsense (a "budget fraction" of `1 - 99.9 =
-98.9`).

**Budget is reported in both ratios and events.** The ratio
(`budget_consumed = 0.5`) is the formal quantity; the event count
("4,990 failures of budget left") is what communicates. Both come out of
the same accounting.

**Burn-rate evaluation requires both windows.** This is the load-bearing
decision from the SRE Workbook — see ERROR_BUDGETS.md. A long-window-only
alert is slow; a short-window-only alert is twitchy. Requiring both gives
significance *and* fast resolution. The implementation takes the
most-severe tier both windows clear, with a tiny epsilon so an
exact-threshold burn rate (computed as 0.9999999 by floating point)
isn't lost.

**Projection is linear and honest about it.** `days_to_exhaustion` is an
"if today repeats" number, not a forecast. It returns `None` when there's
no burn (nothing to project) and `0` when already exhausted, so callers
don't have to special-case those.

## What v0 leaves out

- **No metrics source.** You supply good/total counts; v0 doesn't query
  Prometheus or a warehouse. A thin adapter that turns a Prometheus
  query into the counts is the obvious next step and the most useful.
- **No latency-SLO-from-histograms.** v0 takes a precomputed good/total
  ratio. Computing "proportion under 300ms" from histogram buckets is a
  natural addition.
- **No history.** `account` computes status from the counts you give it;
  it doesn't store a rolling window. A small store would let it track
  burn over time without re-supplying counts.
- **No alert delivery.** It decides whether to alert and at what
  severity; delivering the page is the alert manager's job (or
  incident-pilot's).

Each is a clear extension. v0 is the correct, auditable core of SLO math
and burn-rate alerting.
