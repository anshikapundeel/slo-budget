# Error budgets, concretely

Most explanations of error budgets stay abstract — "align reliability
with business goals," "a shared language for risk." True, but it doesn't
tell you what to compute. This doc is the concrete version: the actual
arithmetic, what each number means, and how to alert on it without
drowning in pages. It's the reasoning behind slo-budget.

## The one idea

An SLO of 99.9% does not mean "don't fail." It means **0.1% of events
are allowed to fail**, and that 0.1% is a budget you are expected to
spend. Reliability work and feature work are in tension; the error
budget is the currency that makes the tradeoff explicit.

- Budget remaining → ship. Spending budget on shipping is the point.
- Budget low → slow down, raise the bar on risk.
- Budget gone → freeze risky changes, fix reliability until it refills.

That's the whole policy. Everything below is how to compute the numbers
it runs on.

## Accounting: how much is left

Three quantities, all derived from the SLO and the observed counts:

```
budget_fraction = 1 - objective                  # 99.9% -> 0.001
failure_ratio   = bad_events / total_events       # what you observed
budget_consumed = failure_ratio / budget_fraction # the fraction spent
```

Worked example. A 99.9% availability SLO over 28 days, and in that
window you served 9,990,000 requests with 5,000 failures:

```
budget_fraction = 1 - 0.999            = 0.001
failure_ratio   = 5000 / 9_990_000     = 0.0005005
budget_consumed = 0.0005005 / 0.001    = 0.50   -> 50% of budget spent
```

Half the budget, half the window — on track. If instead you'd had 20,000
failures, `budget_consumed` would be ~2.0: the budget is blown twice
over, and the policy says freeze.

It's often clearer to express the budget in **countable events** rather
than ratios. The budget allows `budget_fraction × total` bad events:

```
budget_events = 0.001 × 9_990_000 = 9,990 failures allowed this window
used          = 5,000
remaining     = 4,990 failures of budget left
```

"You have 4,990 error-requests of budget left this month" lands harder
in a standup than "you have 50% of your budget remaining."

## Projection: when will it run out

If you've consumed 50% of the budget in the first 7 days of a 28-day
window, you're burning at a rate that will exhaust it well before the
window closes. A simple linear projection — assume today's rate
continues — answers "if this keeps up, when am I in a freeze?":

```
consumed_per_day = budget_consumed / elapsed_days
days_remaining   = budget_remaining / consumed_per_day
```

This isn't a forecast; it's an "if today repeats" number. That's exactly
the assumption a burn-rate alert makes too, which is the next section.

## Alerting: burn rate, not error rate

The naive approach is to page when the error rate crosses some line. The
problem: a fixed error-rate threshold is either too sensitive (pages on
brief blips that don't threaten the budget) or too slow (by the time it
trips, you've burned most of the budget).

The fix is to alert on **burn rate** — how fast you're spending budget
relative to the rate that exactly exhausts it over the window:

```
burn_rate = failure_ratio / budget_fraction
```

- burn rate 1 → spending exactly the budget over the window. On track.
- burn rate 14.4 → you'd exhaust a 30-day budget in 30/14.4 ≈ 2 days.

Burn rate is self-normalizing: the same burn rate means the same "time
to exhaustion" regardless of the SLO's tightness. That's why it's a
better alerting signal than a raw error rate.

## Why two windows

Alert on burn rate over a single window and you're back to the old
tradeoff:

- A long window (say 1 hour) is slow — you burn budget for an hour
  before it fires.
- A short window (say 5 minutes) is twitchy — one bad five-minute
  stretch pages you for a problem that's already over.

The SRE Workbook's answer: require **both** a long and a short window to
exceed the threshold simultaneously.

- The **long window** gives significance — the problem is real and
  sustained, not a blip.
- The **short window** confirms it's *still happening right now*. This is
  the subtle, important part: when you fix the problem, the short window
  recovers immediately, so the alert clears quickly instead of hanging
  around for the rest of the long window. It also suppresses alerts for
  incidents that already ended.

slo-budget evaluates both and only fires when both exceed the tier.

## The canonical tiers

For a 30-day SLO, the Workbook's recommended tiers (which slo-budget
ships as defaults):

| Tier | Burn rate | Long window | Short window | Meaning |
|---|---|---|---|---|
| fast-burn | 14.4 | 1h | 5m | 2% of 30-day budget in 1h — page now |
| medium-burn | 6 | 6h | 30m | 5% in 6h — page |
| slow-burn | 3 | 24h | 2h | 10% in a day — ticket |
| creep | 1 | 72h | 6h | steady over-spend — ticket |

The fast tiers page (someone wakes up); the slow tiers file a ticket
(handle it in business hours). The severity matches the urgency: a 14.4
burn rate genuinely threatens the budget in hours; a creep at burn rate
1 is a "look at this next sprint" problem.

## Putting it together

A useful monthly rhythm:

1. **`account`** weekly: how much budget is left, and is the projection
   healthy? This drives the ship/slow-down/freeze policy decision.
2. **`burn`** continuously (it's what your alerting evaluates): is the
   budget being spent fast enough *right now* to page someone?

The first is strategy — the budget-as-policy conversation. The second is
operations — the page at 3 AM. Both fall out of the same two inputs: the
SLO and the good/total counts. That's the elegance of the error-budget
model: one number, the budget, ties the long-run reliability policy and
the real-time alerting together.

## References

- Beyer et al., *Site Reliability Engineering* (the SRE book), ch. 3 &
  4 — SLOs and error budgets.
- *The Site Reliability Workbook*, "Alerting on SLOs" — the multi-window
  multi-burn-rate strategy implemented here.
