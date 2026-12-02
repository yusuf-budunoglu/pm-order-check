"""Rule engine: load rules.yaml, run each rule over the orders, return one issue row per hit."""
from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd
import yaml

DEFAULT_RULES = Path(__file__).resolve().parent.parent / "rules.yaml"
OPEN_STATUSES = ("Open", "In Progress", "On Hold")
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
ISSUE_COLS = ["rule_id", "severity", "project_id", "wbs_element", "pm_name", "country", "field", "message"]


def load_orders(path: str | Path) -> pd.DataFrame:
    """Read an order export and parse dates and numbers (blank cells stay empty)."""
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    for c in ("start_date", "end_date", "last_update", "next_milestone"):
        df[c] = pd.to_datetime(df[c].replace("", None), errors="coerce")
    for c in ("order_value", "pct_billed", "pct_complete"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def load_rules(path: str | Path = DEFAULT_RULES) -> list[dict]:
    rules = yaml.safe_load(Path(path).read_text(encoding="utf-8"))["rules"]
    for r in rules:
        missing = {"id", "description", "severity", "field", "check", "message"} - r.keys()
        if missing or r["severity"] not in SEVERITY_ORDER or r["check"] not in CHECKS:
            raise ValueError(f"bad rule {r.get('id')}: missing {missing or '-'}, severity/check unknown?")
    return rules


# Each check returns a boolean Series: True where the rule is violated.
def missing(df, asof, field, **_):
    return df[field].isna() | (df[field].astype(str).str.strip() == "")


def end_before_start(df, asof, **_):
    return df["end_date"] < df["start_date"]


def billed_exceeds_complete(df, asof, **_):
    return df["pct_billed"] > df["pct_complete"]


def stale_update(df, asof, days=30, **_):
    return df["status"].isin(OPEN_STATUSES) & ((asof - df["last_update"]).dt.days > days)


def currency_mismatch(df, asof, expected, **_):
    return df["currency"] != df["country"].map(expected)  # unknown country -> NaN -> flagged


def milestone_overdue(df, asof, **_):
    return df["status"].isin(OPEN_STATUSES) & (df["next_milestone"] < asof)


def duplicate_key(df, asof, field, **_):
    return df[field].duplicated(keep=False) & (df[field].astype(str).str.strip() != "")


CHECKS = {f.__name__: f for f in (missing, end_before_start, billed_exceeds_complete, stale_update,
                                  currency_mismatch, milestone_overdue, duplicate_key)}


def run_rules(df: pd.DataFrame, rules: list[dict], asof: date | pd.Timestamp) -> pd.DataFrame:
    """Return the issue table, sorted by severity then PM then WBS."""
    asof = pd.Timestamp(asof)
    work = df.assign(age_days=(asof - df["last_update"]).dt.days)
    out = []
    for r in rules:
        params = r.get("params") or {}
        hit = work[CHECKS[r["check"]](work, asof, field=r["field"], **params)]
        for row in hit.to_dict("records"):
            if r["check"] == "currency_mismatch":
                row["expected_currency"] = params["expected"].get(row["country"], "?")
            out.append({"rule_id": r["id"], "severity": r["severity"], "project_id": row["project_id"],
                        "wbs_element": row["wbs_element"], "pm_name": row["pm_name"], "country": row["country"],
                        "field": r["field"], "message": r["message"].format(**row)})
    issues = pd.DataFrame(out, columns=ISSUE_COLS)
    key = issues["severity"].map(SEVERITY_ORDER)
    return issues.assign(_s=key).sort_values(["_s", "pm_name", "wbs_element", "rule_id"]).drop(columns="_s").reset_index(drop=True)
