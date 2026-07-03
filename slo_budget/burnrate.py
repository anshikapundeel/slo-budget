"""Multi-window, multi-burn-rate alerting.

This implements the alerting strategy from the Google SRE Workbook
(chapter "Alerting on SLOs"): instead of paging on a raw error rate,
page on the *burn rate* — how fast the error budget is being spent —
measured over two windows at once.

Burn rate
---------
Burn rate is the observed failure ratio divided by the budget fraction:

    burn_rate = failure_ratio / (1 - objective)

A burn rate of 1 means you're spending budget at exactly the rate that
exhausts it precisely at the end of the window. A burn rate of 14.4
means you'd exhaust a 30-day budget in 30/14.4 ≈ 2 days.

Why two windows
---------------
A single long window is slow to fire (you've already burned a lot before
it trips). A single short window is twitchy (one bad minute pages you).
The workbook's fix: require BOTH a long window and a short window to
exceed the threshold. The long window gives significance; the short
window ensures the problem is still happening right now (so the alert
resolves quickly once you've fixed it), and suppresses alerts for
incidents that already ended.

The canonical thresholds (for a 30-day SLO) are:

  | severity | burn rate | long window | short window | budget burned |
  |----------|-----------|-------------|--------------|---------------|
  | page     | 14.4      | 1 hour      | 5 minutes    | 2% in 1h      |
  | page     | 6         | 6 hours     | 30 minutes   | 5% in 6h      |
  | ticket   | 3         | 24 hours    | 2 hours      | 10% in 24h    |
  | ticket   | 1         | 72 hours    | 6 hours      | ~10% in 3d    |

slo-budget ships these as the default tiers; they're configurable.
"""

from __future__ import annotations

from dataclasses import dataclass

from .model import SLO, BurnRateResult, Measurement, Severity


@dataclass
class BurnRateTier:
    """One alerting tier: a burn-rate threshold over a long+short window."""
    name:               str
    burn_rate:          float
    long_window_hours:  float
    short_window_hours: float
    severity:           Severity


# Google SRE Workbook canonical tiers (tuned for a 30-day window, but the
# burn-rate framing is window-relative so they transfer reasonably).
DEFAULT_TIERS = [
    BurnRateTier("fast-burn",   14.4, 1.0,  5.0 / 60.0, Severity.CRITICAL),
    BurnRateTier("medium-burn", 6.0,  6.0,  30.0 / 60.0, Severity.HIGH),
    BurnRateTier("slow-burn",   3.0,  24.0, 2.0,         Severity.MEDIUM),
    BurnRateTier("creep",       1.0,  72.0, 6.0,         Severity.LOW),
]


def burn_rate(slo: SLO, m: Measurement) -> float:
    """Burn rate for a single measurement window."""
    bf = slo.error_budget_fraction
    if bf <= 0:
        return 0.0
    return m.failure_ratio / bf


def evaluate(slo: SLO,
             long_window: Measurement,
             short_window: Measurement,
             tiers: list[BurnRateTier] | None = None) -> BurnRateResult:
    """Evaluate burn-rate alerting for one SLO given a long and short
    window measurement. Fires the most severe tier whose threshold is
    exceeded by BOTH windows.
    """
    tiers = tiers or DEFAULT_TIERS
    long_br = burn_rate(slo, long_window)
    short_br = burn_rate(slo, short_window)

    fired_tier: BurnRateTier | None = None
    # tiers are ordered most-severe first; take the first that both
    # windows exceed. A tiny epsilon avoids losing exact-threshold cases
    # (e.g. a burn rate of 1.0 computed as 0.9999999) to float error.
    eps = 1e-9
    for tier in tiers:
        if (long_br >= tier.burn_rate - eps
                and short_br >= tier.burn_rate - eps):
            fired_tier = tier
            break

    windows = [
        {"role": "long",  "hours": long_window.duration_hours,
         "burn_rate": round(long_br, 2),
         "failure_ratio": round(long_window.failure_ratio, 6)},
        {"role": "short", "hours": short_window.duration_hours,
         "burn_rate": round(short_br, 2),
         "failure_ratio": round(short_window.failure_ratio, 6)},
    ]

    if fired_tier is None:
        return BurnRateResult(
            slo=slo, windows=windows, severity=Severity.INFO, fired=False,
            summary=(
                f"No burn-rate alert. Long-window burn rate {long_br:.2f}, "
                f"short-window {short_br:.2f}; below the lowest tier "
                f"threshold ({tiers[-1].burn_rate})."
            ),
        )

    # time to exhaust the *full* window budget at the long-window burn rate
    hrs_to_exhaust = (slo.window_days * 24) / long_br if long_br > 0 else float("inf")
    return BurnRateResult(
        slo=slo, windows=windows, severity=fired_tier.severity, fired=True,
        summary=(
            f"{fired_tier.name.upper()} burn-rate alert ({fired_tier.severity.value}). "
            f"Burn rate {long_br:.1f} over {long_window.duration_hours:g}h and "
            f"{short_br:.1f} over {short_window.duration_hours:g}h, both above "
            f"the {fired_tier.burn_rate} threshold. At this rate the "
            f"{slo.window_days}-day budget is exhausted in ~{hrs_to_exhaust:.1f} "
            f"hours."
        ),
    )
