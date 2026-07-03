"""Markdown and JSON renderers."""

from __future__ import annotations

import json

from .model import Finding, Severity


_SEV = {
    Severity.CRITICAL: "🔴 CRITICAL",
    Severity.HIGH:     "🔴 HIGH",
    Severity.MEDIUM:   "🟠 MEDIUM",
    Severity.LOW:      "🟡 LOW",
    Severity.INFO:     "🔵 INFO",
}


def _sorted(findings: list[Finding]) -> list[Finding]:
    return sorted(findings, key=lambda f: f.severity.rank(), reverse=True)


def render_markdown(title: str, findings: list[Finding]) -> str:
    findings = _sorted(findings)
    L = [f"# slo-budget — {title}", ""]
    worst = findings[0].severity if findings else Severity.INFO
    L.append(f"- **Findings:** {len(findings)}  "
             f"**Highest severity:** {_SEV[worst]}")
    L.append("")
    L.append("---")
    L.append("")
    if not findings:
        L.append("**No findings.**")
        return "\n".join(L)
    for i, f in enumerate(findings, 1):
        L.append(f"## {i}. {f.title}")
        L.append("")
        L.append(f"**Severity:** {_SEV[f.severity]} &nbsp; **Rule:** `{f.rule_id}`")
        L.append("")
        L.append(f"**Summary.** {f.summary}")
        L.append("")
        L.append(f"**Suggested action.** {f.suggestion}")
        L.append("")
        if f.evidence:
            L.append("**Evidence.**")
            for e in f.evidence:
                L.append(f"- {e.text}")
            L.append("")
        L.append("---")
        L.append("")
    return "\n".join(L)


def render_json(title: str, findings: list[Finding]) -> str:
    findings = _sorted(findings)
    worst = findings[0].severity.value if findings else "info"
    return json.dumps({
        "title": title,
        "highest_severity": worst,
        "findings": [
            {
                "rule_id":    f.rule_id,
                "title":      f.title,
                "severity":   f.severity.value,
                "summary":    f.summary,
                "suggestion": f.suggestion,
                "evidence":   [{"text": e.text, "value": e.value} for e in f.evidence],
            }
            for f in findings
        ],
    }, indent=2, default=str)
