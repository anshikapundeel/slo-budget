"""Data model for slo-budget.

The vocabulary is the SRE-canonical one (Google SRE book / workbook):

  SLI   — Service Level Indicator: a measured ratio of good events to
          total events. "Proportion of requests served in < 300ms."
          "Proportion of requests that returned non-5xx."
  SLO   — Service Level Objective: the target for an SLI over a window.
          "99.9% of requests succeed over 28 days."
  Error budget — the allowed amount of failure: (1 - SLO) of the total.
          A 99.9% SLO over 28 days permits 0.1% of requests to fail;
          that 0.1% IS the budget. Spending it is normal; running out
          means you stop shipping risk until it refills.
  Burn rate — how fast you're spending the budget relative to the rate
          that would exactly exhaust it over the window. Burn rate 1 =
          on track to spend exactly the budget. Burn rate 14.4 = you'll
          exhaust a 30-day budget in ~2 days.

Everything downstream (accounting, burn-rate alerting, reporting) is
computed from these types plus a window of measured good/total counts.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Severity(str, Enum):
    INFO     = "info"
    LOW      = "low"
    MEDIUM   = "medium"
    HIGH     = "high"
    CRITICAL = "critical"

    def rank(self) -> int:
        return {"info": 0, "low": 1, "medium": 2,
                "high": 3, "critical": 4}[self.value]


@dataclass
class SLO:
    """A service level objective.

    objective is the target as a fraction in (0, 1) — 0.999 for 99.9%.
    window_days is the rolling window the objective is measured over.
    """
    name:        str
    objective:   float           # e.g. 0.999
    window_days: int = 28
    description: str = ""

    def __post_init__(self):
        if not 0.0 < self.objective < 1.0:
            raise ValueError(
                f"SLO {self.name!r}: objective must be a fraction in (0,1), "
                f"got {self.objective}. (99.9% is 0.999, not 99.9.)"
            )
        if self.window_days <= 0:
            raise ValueError(f"SLO {self.name!r}: window_days must be positive")

    @property
    def error_budget_fraction(self) -> float:
        """The fraction of events allowed to be bad. 99.9% -> 0.001."""
        return 1.0 - self.objective


@dataclass
class Measurement:
    """Good/total event counts over some sub-window, plus its duration.

    A burn-rate alert evaluates several windows (e.g. 1h and 5m); each is
    a Measurement. For simple accounting over the whole SLO window, one
    Measurement covering the window is enough.
    """
    good:        int
    total:       int
    duration_hours: float = 0.0

    @property
    def bad(self) -> int:
        return max(0, self.total - self.good)

    @property
    def failure_ratio(self) -> float:
        if self.total <= 0:
            return 0.0
        return self.bad / self.total

    @property
    def success_ratio(self) -> float:
        if self.total <= 0:
            return 1.0
        return self.good / self.total


@dataclass
class Evidence:
    text:  str
    value: object = None


@dataclass
class Finding:
    rule_id:    str
    title:      str
    severity:   Severity
    summary:    str
    suggestion: str
    evidence:   list[Evidence] = field(default_factory=list)


@dataclass
class BudgetStatus:
    """Result of error-budget accounting for one SLO over its window."""
    slo:               SLO
    good:              int
    total:             int
    # fractions
    failure_ratio:     float
    budget_fraction:   float          # allowed failure fraction
    budget_consumed:   float          # 0..>1 ; >1 means budget blown
    budget_remaining:  float          # 1 - consumed (can go negative)
    # absolute event counts
    budget_events_total:     float    # how many bad events the budget allows
    budget_events_used:      int      # bad events observed
    budget_events_remaining: float

    @property
    def is_exhausted(self) -> bool:
        return self.budget_remaining <= 0.0

    @property
    def met(self) -> bool:
        """Is the SLO currently met over the window?"""
        return self.success_ratio >= self.slo.objective

    @property
    def success_ratio(self) -> float:
        if self.total <= 0:
            return 1.0
        return self.good / self.total


@dataclass
class BurnRateResult:
    """One burn-rate alert evaluation across configured windows."""
    slo:      SLO
    windows:  list           # list of dicts: window_hours, burn_rate, ...
    severity: Severity
    fired:    bool
    summary:  str
