"""Optional AI summary. Default is a deterministic template, so everything works offline.

Set PMCHECK_LLM=agy to ask a local `agy` CLI to write the summary instead. Only aggregated
counts are put in the prompt (no customer names, no order lines). Any failure falls back
to the template.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

MODEL = "gemini-4-hydrogen-medium"


def agy_path() -> str:
    return str(Path(os.environ.get("LOCALAPPDATA", "")) / "agy" / "bin" / "agy.exe")


def template_summary(facts: dict) -> str:
    """Deterministic plain-English summary from aggregated facts."""
    top_rule = max(facts["by_rule"], key=facts["by_rule"].get) if facts["by_rule"] else None
    top_pm = max(facts["by_pm"], key=facts["by_pm"].get) if facts["by_pm"] else None
    if not facts["issues"]:
        return f"{facts['orders']} orders checked, no issues found."
    return (f"{facts['orders']} orders checked, {facts['issues']} issues on {facts['orders_with_issues']} orders "
            f"({facts['high']} high severity). Most common: {top_rule} ({facts['by_rule'][top_rule]} cases). "
            f"Most items to fix: {top_pm} ({facts['by_pm'][top_pm]}). "
            f"Country with the most issues: {max(facts['by_country'], key=facts['by_country'].get)}.")


def build_prompt(facts: dict) -> str:
    return ("You are helping a project management team lead. Write a 3 sentence plain-English summary of this "
            "weekly project order data-quality check and suggest one process improvement. Use only these numbers: "
            f"{facts}. Do not use any tools.")


def summarize(facts: dict) -> tuple[str, str]:
    """Return (text, source) where source is 'template' or 'agy'."""
    if os.environ.get("PMCHECK_LLM") == "agy":
        try:
            res = subprocess.run([agy_path(), "-p", build_prompt(facts), "--model", MODEL],
                                 capture_output=True, text=True, timeout=120)
            if res.returncode == 0 and res.stdout.strip():
                return res.stdout.strip(), "agy"
        except (OSError, subprocess.SubprocessError):
            pass
    return template_summary(facts), "template"
