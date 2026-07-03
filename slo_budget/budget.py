"""Error-budget accounting.

Given an SLO and the good/total event counts over its window, compute how
much of the error budget has been consumed, how much remains, and a
projection of when it will be exhausted at the current rate.

The math, stated plainly
------------------------
  budget_fraction   = 1 - objective              (allowed failure fraction)
  failure_ratio     = bad / total                (observed failure fraction)
  budget_consumed   = failure_ratio / budget_fraction

So an SLO of 99.9% (budget_fraction 0.001) with an observed failure ratio
of 0.0005 has consumed 0.5 — half the budget. A failure ratio of 0.002
has consumed 2.0 — the budget is blown twice over.

In absolute events: the budget allows budget_fraction * total bad events.
Comparing that to the observed bad count gives the same ratio in
countable terms, which is often easier to communicate ("you have 1,240
error-requests of budget left this month").
"""

from __future__ import annotations

from .model import SLO, BudgetStatus


def account(slo: SLO, good: int, total: int) -> BudgetStatus:
    if total < 0 or good < 0 or good > total:
        raise ValueError(
            f"invalid counts for SLO {slo.name!r}: good={good}, total={total}"
        )
    budget_fraction = slo.error_budget_fraction
    bad = total - good
    failure_ratio = (bad / total) if total > 0 else 0.0

    budget_consumed = (failure_ratio / budget_fraction) if budget_fraction > 0 else 0.0
    budget_remaining = 1.0 - budget_consumed

    budget_events_total = budget_fraction * total
    budget_events_remaining = budget_events_total - bad

    return BudgetStatus(
        slo=slo,
        good=good,
        total=total,
        failure_ratio=failure_ratio,
        budget_fraction=budget_fraction,
        budget_consumed=budget_consumed,
        budget_remaining=budget_remaining,
        budget_events_total=budget_events_total,
        budget_events_used=bad,
        budget_events_remaining=budget_events_remaining,
    )


def days_to_exhaustion(status: BudgetStatus, elapsed_days: float) -> float | None:
    """Project days until the budget is exhausted at the current burn rate.

    Uses consumed-so-far over elapsed time to estimate a daily burn, then
    extrapolates the remaining budget. Returns:
      - None if budget isn't being consumed (no burn, or already refilled),
      - 0.0 if already exhausted,
      - otherwise the projected days remaining.

    This is a simple linear projection — it assumes the current rate
    continues, which is exactly the assumption a burn-rate alert makes.
    It is not a forecast; it's a "if today repeats" number.
    """
    if status.is_exhausted:
        return 0.0
    if elapsed_days <= 0:
        return None
    consumed_per_day = status.budget_consumed / elapsed_days
    if consumed_per_day <= 0:
        return None
    return status.budget_remaining / consumed_per_day
