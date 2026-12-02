"""CLI: python -m pmcheck run data/project_orders.csv --out out/"""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from .report import write_all
from .rules import DEFAULT_RULES, load_orders, load_rules, run_rules


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="pmcheck", description="Check project order exports for data quality issues.")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="run all rules and write the reports")
    r.add_argument("csv")
    r.add_argument("--out", default="out")
    r.add_argument("--rules", default=str(DEFAULT_RULES))
    r.add_argument("--asof", default=None, help="date the check is 'as of' (YYYY-MM-DD, default today)")
    args = p.parse_args(argv)
    asof = pd.Timestamp(args.asof) if args.asof else pd.Timestamp.today().normalize()
    try:
        orders, rules = load_orders(args.csv), load_rules(args.rules)
    except (OSError, ValueError, KeyError) as e:
        raise SystemExit(f"error: {e}")
    issues = run_rules(orders, rules, asof)
    info = write_all(orders, issues, rules, asof, args.out)
    print(f"{len(orders)} orders, {len(issues)} issues on {issues['wbs_element'].nunique()} WBS elements (as of {asof:%Y-%m-%d})")
    desc = {x["id"]: x["description"] for x in rules}
    for rid, n in issues["rule_id"].value_counts().sort_index().items():
        print(f"  {rid}  {n:>3}  {desc[rid]}")
    print(f"{info['emails']} email drafts, summary source: {info['summary_source']}")
    print(f"HTML report: {Path(args.out).resolve() / 'report.html'}")
