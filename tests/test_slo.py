"""Tests for slo-budget."""

import math
from pathlib import Path

import pytest

from slo_budget.analyze  import budget_findings, burnrate_findings
from slo_budget.budget   import account, days_to_exhaustion
from slo_budget.burnrate import DEFAULT_TIERS, burn_rate, evaluate
from slo_budget.loader   import load_account, load_burn
from slo_budget.model    import SLO, Measurement, Severity

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


# --- SLO model --------------------------------------------------------------

def test_slo_rejects_percentage_mistake():
    # 99.9 instead of 0.999 is the classic error; we catch it.
    with pytest.raises(ValueError):
        SLO("x", objective=99.9)


def test_slo_rejects_bad_window():
    with pytest.raises(ValueError):
        SLO("x", objective=0.999, window_days=0)


def test_error_budget_fraction():
    slo = SLO("x", objective=0.999)
    assert abs(slo.error_budget_fraction - 0.001) < 1e-12


# --- budget accounting ------------------------------------------------------

def test_account_half_budget_consumed():
    # 99.9% SLO -> budget 0.001. Observed failure 0.0005 -> half consumed.
    slo = SLO("x", objective=0.999)
    status = account(slo, good=999_500, total=1_000_000)
    assert abs(status.failure_ratio - 0.0005) < 1e-9
    assert abs(status.budget_consumed - 0.5) < 1e-6
    assert abs(status.budget_remaining - 0.5) < 1e-6
    assert not status.is_exhausted
    assert status.met


def test_account_budget_blown():
    slo = SLO("x", objective=0.999)
    # failure 0.002 = 2x the 0.001 budget
    status = account(slo, good=998_000, total=1_000_000)
    assert abs(status.budget_consumed - 2.0) < 1e-6
    assert status.budget_remaining < 0
    assert status.is_exhausted
    assert not status.met


def test_account_perfect_no_consumption():
    slo = SLO("x", objective=0.99)
    status = account(slo, good=1000, total=1000)
    assert status.budget_consumed == 0.0
    assert status.budget_remaining == 1.0


def test_account_rejects_bad_counts():
    slo = SLO("x", objective=0.99)
    with pytest.raises(ValueError):
        account(slo, good=10, total=5)


def test_budget_events_accounting():
    slo = SLO("x", objective=0.99)  # budget 0.01
    status = account(slo, good=9900, total=10000)  # 100 bad, exactly budget
    assert abs(status.budget_events_total - 100.0) < 1e-6
    assert status.budget_events_used == 100
    assert abs(status.budget_events_remaining) < 1e-6


# --- projection -------------------------------------------------------------

def test_days_to_exhaustion_linear():
    slo = SLO("x", objective=0.999, window_days=28)
    status = account(slo, good=999_750, total=1_000_000)  # consumed 0.25
    # consumed 0.25 over 7 days -> 0.0357/day -> 0.75 remaining -> ~21 days
    dte = days_to_exhaustion(status, elapsed_days=7)
    assert dte is not None
    assert 20 < dte < 22


def test_days_to_exhaustion_none_when_no_burn():
    slo = SLO("x", objective=0.999)
    status = account(slo, good=1_000_000, total=1_000_000)
    assert days_to_exhaustion(status, elapsed_days=7) is None


# --- burn rate --------------------------------------------------------------

def test_burn_rate_one_is_on_track():
    slo = SLO("x", objective=0.999)  # budget 0.001
    m = Measurement(good=9990, total=10000, duration_hours=1)  # failure 0.001
    assert abs(burn_rate(slo, m) - 1.0) < 1e-6


def test_burn_rate_high():
    slo = SLO("x", objective=0.999)
    m = Measurement(good=9850, total=10000, duration_hours=1)  # failure 0.015
    assert abs(burn_rate(slo, m) - 15.0) < 1e-6


def test_evaluate_fires_fast_burn():
    slo = SLO("x", objective=0.999, window_days=30)
    long_w  = Measurement(good=9850, total=10000, duration_hours=1.0)   # br 15
    short_w = Measurement(good=985,  total=1000,  duration_hours=0.083) # br 15
    res = evaluate(slo, long_w, short_w)
    assert res.fired
    assert res.severity == Severity.CRITICAL


def test_evaluate_no_fire_when_short_window_clean():
    # long window bad, but short window recovered -> should NOT fire
    slo = SLO("x", objective=0.999, window_days=30)
    long_w  = Measurement(good=9850, total=10000, duration_hours=1.0)  # br 15
    short_w = Measurement(good=1000, total=1000,  duration_hours=0.083) # br 0
    res = evaluate(slo, long_w, short_w)
    assert not res.fired


def test_evaluate_quiet_when_healthy():
    slo = SLO("x", objective=0.999, window_days=30)
    # failure 1/10000 = 0.0001; burn rate 0.0001/0.001 = 0.1, well below
    # the lowest tier (1.0), so nothing fires.
    m = Measurement(good=9999, total=10000, duration_hours=1.0)
    res = evaluate(slo, m, m)
    assert not res.fired
    assert res.severity == Severity.INFO


def test_evaluate_creep_tier_fires_at_burn_rate_one():
    slo = SLO("x", objective=0.999, window_days=30)
    # failure 0.001 -> burn rate exactly 1.0 -> hits the "creep" tier.
    m = Measurement(good=9990, total=10000, duration_hours=1.0)
    res = evaluate(slo, m, m)
    assert res.fired and res.severity == Severity.LOW


# --- findings ---------------------------------------------------------------

def test_budget_findings_exhausted_is_high():
    slo = SLO("x", objective=0.999)
    status = account(slo, good=998_000, total=1_000_000)
    fs = budget_findings(status)
    assert any(f.rule_id == "budget.exhausted" and f.severity == Severity.HIGH
               for f in fs)


def test_budget_findings_healthy_is_info():
    slo = SLO("x", objective=0.99)
    status = account(slo, good=999_000, total=1_000_000)  # consumed 0.1
    fs = budget_findings(status)
    assert any(f.rule_id == "budget.healthy" for f in fs)


def test_burnrate_findings_present_when_fired():
    slo = SLO("x", objective=0.999, window_days=30)
    long_w  = Measurement(good=9850, total=10000, duration_hours=1.0)
    short_w = Measurement(good=985,  total=1000,  duration_hours=0.083)
    res = evaluate(slo, long_w, short_w)
    fs = burnrate_findings(res)
    assert len(fs) == 1 and fs[0].severity == Severity.CRITICAL


# --- loader / end-to-end ----------------------------------------------------

def test_load_account_fixture():
    rows = load_account(EXAMPLES / "slos.json")
    assert len(rows) == 3
    names = {r[0].name for r in rows}
    assert "checkout-availability" in names


def test_load_burn_fixture():
    rows = load_burn(EXAMPLES / "burn.json")
    assert len(rows) == 2


def test_end_to_end_account_fixture():
    findings = []
    for slo, good, total, elapsed in load_account(EXAMPLES / "slos.json"):
        status = account(slo, good, total)
        findings.extend(budget_findings(status, elapsed))
    # checkout: failure 5000/9990000 ~ 0.0005 vs budget 0.001 -> ~50% -> low/healthy
    # search: failure 100000/5000000 = 0.02 vs budget 0.01 -> blown -> exhausted
    ids = {f.rule_id for f in findings}
    assert "budget.exhausted" in ids   # the search SLO is blown


def test_end_to_end_burn_fixture():
    findings = []
    for slo, lw, sw in load_burn(EXAMPLES / "burn.json"):
        res = evaluate(slo, lw, sw)
        findings.extend(burnrate_findings(res))
    # checkout fires (br 15), api does not (br ~0.5)
    assert any(f.rule_id == "burnrate.alert" for f in findings)
