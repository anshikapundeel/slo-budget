"""slo-budget command-line interface.

    # Error-budget accounting + reporting over the SLO window
    slo-budget account --config examples/slos.json

    # Multi-window burn-rate alerting
    slo-budget burn --config examples/burn.json

    # JSON output for CI / dashboards
    slo-budget account --config examples/slos.json --format json

    # CI gate: exit 1 if any finding at/above a severity
    slo-budget burn --config examples/burn.json --fail-at high

    # Quick one-off without a config file
    slo-budget calc --objective 0.999 --good 9985000 --total 9990000 --window-days 28

The 'account' command answers "how much budget is left, and what should
we do about it?". The 'burn' command answers "should this page someone
right now?". 'calc' is a no-config shortcut for a single SLO.
"""

from __future__ import annotations

import argparse
import logging
import sys

from .analyze  import budget_findings, burnrate_findings
from .budget   import account as do_account
from .burnrate import evaluate as do_burn
from .loader   import load_account, load_burn
from .model    import SLO, Finding, Measurement, Severity
from .report   import render_json, render_markdown

_SEV_RANK = {"info": 0, "low": 1, "medium": 2, "high": 3, "critical": 4}


def _emit(title, findings, args) -> int:
    out = (render_json(title, findings) if args.format == "json"
           else render_markdown(title, findings))
    if args.output:
        from pathlib import Path
        Path(args.output).write_text(out, encoding="utf-8")
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        print(out)
    if args.fail_at:
        worst = max((f.severity.rank() for f in findings), default=0)
        if worst >= _SEV_RANK[args.fail_at]:
            print(f"\nslo-budget: a finding at/above {args.fail_at!r} is present; "
                  f"failing.", file=sys.stderr)
            return 1
    return 0


def _cmd_account(args) -> int:
    findings: list[Finding] = []
    for slo, good, total, elapsed in load_account(args.config):
        status = do_account(slo, good, total)
        findings.extend(budget_findings(status, elapsed))
    return _emit("error budget accounting", findings, args)


def _cmd_burn(args) -> int:
    findings: list[Finding] = []
    for slo, long_w, short_w in load_burn(args.config):
        result = do_burn(slo, long_w, short_w)
        fs = burnrate_findings(result)
        if not fs:
            # emit an INFO so the report isn't empty when nothing fired
            findings.append(Finding(
                rule_id="burnrate.ok", title=f"No burn-rate alert for {slo.name!r}",
                severity=Severity.INFO, summary=result.summary,
                suggestion="No action.", evidence=[]))
        findings.extend(fs)
    return _emit("burn-rate alerting", findings, args)


def _cmd_calc(args) -> int:
    slo = SLO(name=args.name, objective=args.objective,
              window_days=args.window_days)
    status = do_account(slo, args.good, args.total)
    findings = budget_findings(status, args.elapsed_days)
    return _emit(f"budget for {slo.name}", findings, args)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="slo-budget",
        description="SLO error-budget accounting and multi-window burn-rate "
                    "alerting.",
    )
    p.add_argument("--debug", action="store_true")
    sub = p.add_subparsers(dest="command", required=True)

    def common(sp):
        sp.add_argument("--format", choices=["markdown", "json"], default="markdown")
        sp.add_argument("--output", "-o")
        sp.add_argument("--fail-at", choices=list(_SEV_RANK.keys()),
                        help="exit 1 if any finding at/above this severity")

    a = sub.add_parser("account", help="error-budget accounting from a config")
    a.add_argument("--config", required=True)
    common(a)
    a.set_defaults(func=_cmd_account)

    b = sub.add_parser("burn", help="multi-window burn-rate alerting from a config")
    b.add_argument("--config", required=True)
    common(b)
    b.set_defaults(func=_cmd_burn)

    c = sub.add_parser("calc", help="one-off budget calc for a single SLO")
    c.add_argument("--name", default="slo")
    c.add_argument("--objective", type=float, required=True,
                   help="target as a fraction, e.g. 0.999 for 99.9%%")
    c.add_argument("--good", type=int, required=True)
    c.add_argument("--total", type=int, required=True)
    c.add_argument("--window-days", type=int, default=28)
    c.add_argument("--elapsed-days", type=float, default=None)
    common(c)
    c.set_defaults(func=_cmd_calc)

    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )
    try:
        return args.func(args)
    except (ValueError, KeyError, FileNotFoundError) as exc:
        print(f"slo-budget: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
