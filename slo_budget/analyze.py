"""Turn budget accounting and burn-rate evaluation into findings.

This is the layer that produces the actionable output, in the same
finding/evidence shape as the rest of the stack (perf-advisor,
regression-radar, deploy-risk, incident-pilot, llm-perf-probe).

Two finding sources:
  - budget status: how much error budget is left, and what that implies
    for shipping risk (the budget-as-policy decision).
  - burn rate: whether the current burn warrants paging.
"""

from __future__ import annotations

from .budget import days_to_exhaustion
from .model  import (
    BudgetStatus, BurnRateResult, Evidence, Finding, Severity,
)


def budget_findings(status: BudgetStatus,
                    elapsed_days: float | None = None) -> list[Finding]:
    slo = status.slo
    pct_consumed = status.budget_consumed * 100.0
    pct_remaining = status.budget_remaining * 100.0
    findings: list[Finding] = []

    if status.is_exhausted:
        over = (status.budget_consumed - 1.0) * 100.0
        findings.append(Finding(
            rule_id="budget.exhausted",
            title=f"Error budget exhausted for {slo.name!r}",
            severity=Severity.HIGH,
            summary=(
                f"The {slo.objective*100:.3g}% SLO over {slo.window_days} days "
                f"has consumed {pct_consumed:.0f}% of its error budget "
                f"({over:.0f}% over). Observed success "
                f"{status.success_ratio*100:.3f}% vs target "
                f"{slo.objective*100:.3f}%."
            ),
            suggestion=(
                "Budget is spent. The SRE-standard response is to freeze "
                "risky changes and redirect effort to reliability until the "
                "budget refills: stop feature rollouts to this service, "
                "prioritize the reliability backlog, and review what consumed "
                "the budget in a postmortem. Shipping more risk now spends a "
                "budget you don't have."
            ),
            evidence=[
                Evidence(text=f"budget consumed {pct_consumed:.0f}%",
                         value=status.budget_consumed),
                Evidence(text=f"success {status.success_ratio*100:.3f}% "
                              f"vs target {slo.objective*100:.3f}%",
                         value=status.success_ratio),
            ],
        ))
    elif status.budget_remaining < 0.25:
        findings.append(Finding(
            rule_id="budget.low",
            title=f"Error budget low for {slo.name!r}",
            severity=Severity.MEDIUM,
            summary=(
                f"Only {pct_remaining:.0f}% of the error budget remains "
                f"({pct_consumed:.0f}% consumed) for the {slo.objective*100:.3g}% "
                f"SLO over {slo.window_days} days."
            ),
            suggestion=(
                "Budget is running low. Slow down risky changes, raise the bar "
                "on what ships to this service, and make sure the reliability "
                "backlog is getting attention before the budget runs out."
            ),
            evidence=[
                Evidence(text=f"budget remaining {pct_remaining:.0f}%",
                         value=status.budget_remaining),
                Evidence(text=f"~{status.budget_events_remaining:.0f} bad-events "
                              f"of budget left",
                         value=status.budget_events_remaining),
            ],
        ))
    else:
        findings.append(Finding(
            rule_id="budget.healthy",
            title=f"Error budget healthy for {slo.name!r}",
            severity=Severity.INFO,
            summary=(
                f"{pct_remaining:.0f}% of the error budget remains for the "
                f"{slo.objective*100:.3g}% SLO over {slo.window_days} days. "
                f"Success {status.success_ratio*100:.3f}%."
            ),
            suggestion="Healthy. Budget is available to spend on shipping — "
                       "that's what it's for.",
            evidence=[
                Evidence(text=f"budget remaining {pct_remaining:.0f}%",
                         value=status.budget_remaining),
            ],
        ))

    if elapsed_days is not None and not status.is_exhausted:
        dte = days_to_exhaustion(status, elapsed_days)
        if dte is not None and dte < slo.window_days:
            findings.append(Finding(
                rule_id="budget.projection",
                title=f"Budget projected to exhaust before window end "
                      f"({slo.name!r})",
                severity=Severity.MEDIUM if dte > 3 else Severity.HIGH,
                summary=(
                    f"At the burn rate of the last {elapsed_days:g} days, the "
                    f"error budget is projected to exhaust in ~{dte:.1f} days — "
                    f"before the {slo.window_days}-day window closes."
                ),
                suggestion=(
                    "The current burn rate is unsustainable for the window. "
                    "Investigate what's consuming budget now; if it continues "
                    "you'll be in a freeze before the period ends."
                ),
                evidence=[Evidence(
                    text=f"~{dte:.1f} days to exhaustion at current burn",
                    value=dte)],
            ))

    return findings


def burnrate_findings(result: BurnRateResult) -> list[Finding]:
    if not result.fired:
        return []
    long_w = next((w for w in result.windows if w["role"] == "long"), {})
    short_w = next((w for w in result.windows if w["role"] == "short"), {})
    return [Finding(
        rule_id="burnrate.alert",
        title=f"Burn-rate alert for {result.slo.name!r}",
        severity=result.severity,
        summary=result.summary,
        suggestion=(
            "This is a page-worthy burn rate: the budget is being spent fast "
            "enough to matter now. Treat it as an active incident — find the "
            "source of the elevated failure rate and stop the bleed. The short "
            "window confirms it's still happening, so the alert will clear once "
            "you've fixed it."
        ),
        evidence=[
            Evidence(text=f"long-window burn rate {long_w.get('burn_rate')}",
                     value=long_w.get("burn_rate")),
            Evidence(text=f"short-window burn rate {short_w.get('burn_rate')}",
                     value=short_w.get("burn_rate")),
        ],
    )]
