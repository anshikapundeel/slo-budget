"""slo-budget — SLO error-budget accounting and burn-rate alerting.

    from slo_budget.model    import SLO, Measurement
    from slo_budget.budget   import account
    from slo_budget.burnrate import evaluate
    from slo_budget.analyze  import budget_findings, burnrate_findings
    from slo_budget.report   import render_markdown

    slo    = SLO("checkout", objective=0.999, window_days=28)
    status = account(slo, good=9_985_000, total=9_990_000)
    print(render_markdown("budget", budget_findings(status, elapsed_days=14)))
"""

__version__ = "0.1.0"
