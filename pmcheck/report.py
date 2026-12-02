"""Outputs: issue table CSV, per-PM email drafts, weekly country summary, static HTML report."""
from __future__ import annotations

from html import escape
from pathlib import Path

import pandas as pd

from .ai import summarize
from .rules import OPEN_STATUSES

# ESTIMATE assumptions (not measured, replace with real timings from the team)
ASSUME = {"scan_min_per_order": 1.0, "triage_min_per_issue": 0.5, "checks_per_week": 1}


def facts(orders: pd.DataFrame, issues: pd.DataFrame) -> dict:
    return {"orders": len(orders), "issues": len(issues), "orders_with_issues": int(issues["wbs_element"].nunique()),
            "high": int((issues["severity"] == "high").sum()), "by_rule": issues["rule_id"].value_counts().to_dict(),
            "by_pm": issues["pm_name"].value_counts().to_dict(), "by_country": issues["country"].value_counts().to_dict()}


def country_summary(orders: pd.DataFrame, issues: pd.DataFrame, asof: pd.Timestamp) -> pd.DataFrame:
    g = orders.groupby("country")
    s = pd.DataFrame({"orders": g.size(), "open": g["status"].apply(lambda x: x.isin(OPEN_STATUSES).sum()),
                      "completed": g["status"].apply(lambda x: (x == "Completed").sum()),
                      "milestones_next_7d": g["next_milestone"].apply(lambda x: ((x >= asof) & (x <= asof + pd.Timedelta(days=7))).sum())})
    s["issues"] = issues.groupby("country").size()
    s["high_issues"] = issues[issues["severity"] == "high"].groupby("country").size()
    flagged = issues.groupby("country")["wbs_element"].nunique()
    s["pct_orders_flagged"] = (flagged / s["orders"] * 100).round(1)
    return s.fillna(0).astype({"issues": int, "high_issues": int}).reset_index()


def email_drafts(issues: pd.DataFrame, asof: pd.Timestamp) -> dict[str, str]:
    """One Markdown email draft per PM, grouped by severity."""
    out = {}
    for pm, g in issues.groupby("pm_name"):
        lines = [f"Subject: Please fix {len(g)} project order items in SAP ({asof:%Y-%m-%d})", "",
                 f"Hi {pm.split()[0]},", "",
                 f"The weekly order check found {len(g)} items on your orders. Please update them in SAP this week "
                 "and reply if something is intentional.", ""]
        for sev in ("high", "medium", "low"):
            part = g[g["severity"] == sev]
            if len(part):
                lines += [f"### {sev.capitalize()} priority ({len(part)})", ""]
                lines += [f"- [{r.rule_id}] {r.message}" for r in part.itertuples()] + [""]
        lines += ["Thanks,", "Project office", "", "_Automated draft from pmcheck, please review before sending._"]
        out[pm] = "\n".join(lines)
    return out


def time_saved(orders: pd.DataFrame, issues: pd.DataFrame) -> dict:
    """ESTIMATE of detection/triage time per PM per week. Fixing the items takes the same either way."""
    n_pm = orders["pm_name"].nunique()
    manual = len(orders) / n_pm * ASSUME["scan_min_per_order"] * ASSUME["checks_per_week"]
    auto = len(issues) / n_pm * ASSUME["triage_min_per_issue"]
    return {"manual_min": round(manual, 1), "auto_min": round(auto, 1), "saved_min": round(manual - auto, 1), "pms": n_pm}


def estimate_text(t: dict) -> str:
    return (f"ESTIMATE, not a measurement. Assumptions: a PM scans each of their orders by hand for these checks at "
            f"{ASSUME['scan_min_per_order']} min per order, once per week; with the tool they only read the flagged "
            f"items at {ASSUME['triage_min_per_issue']} min each. With {t['pms']} PMs in this data: about "
            f"{t['manual_min']} min manual vs {t['auto_min']} min automated, so roughly {t['saved_min']} min saved per PM per week. "
            "Time to actually fix the items is the same in both cases and is not counted. Replace the assumptions with real timings.")


def _bars(series: pd.Series, title: str) -> str:
    top = max(series.max(), 1)
    rows = "".join(f"<tr><td>{escape(str(k))}</td><td class=n>{v}</td><td><div class=bar style='width:{v / top * 100:.0f}%'></div></td></tr>"
                   for k, v in series.items())
    return f"<h2>{escape(title)}</h2><table>{rows}</table>"


def html_report(orders, issues, cs, summary, source, est, asof, descr: dict[str, str]) -> str:
    by_rule = issues["rule_id"].value_counts().sort_index()
    by_rule.index = [f"{i}: {descr.get(i, '')}" for i in by_rule.index]
    cs_html = cs.to_html(index=False, border=0, escape=True)
    rows = "".join(f"<tr class={r.severity}><td>{r.rule_id}</td><td>{r.severity}</td><td>{escape(r.pm_name)}</td>"
                   f"<td>{r.country}</td><td>{escape(r.message)}</td></tr>" for r in issues.itertuples())
    css = ("body{font:15px/1.5 system-ui,Segoe UI,Arial,sans-serif;max-width:1000px;margin:2rem auto;padding:0 1rem;color:#1b2430}"
           "table{border-collapse:collapse;width:100%;margin-bottom:1rem}td,th{padding:4px 8px;border-bottom:1px solid #e3e7ec;text-align:left}"
           ".n{width:3rem;text-align:right}.bar{height:12px;background:#2f6fdb;border-radius:3px}"
           ".high td:nth-child(2){color:#b42318;font-weight:600}.medium td:nth-child(2){color:#b25e09}"
           ".note{background:#f3f6fa;border-left:4px solid #2f6fdb;padding:.6rem 1rem;margin:1rem 0}h1{margin-bottom:0}")
    return (f"<!doctype html><html lang=en><head><meta charset=utf-8><title>Project order check {asof:%Y-%m-%d}</title>"
            f"<style>{css}</style></head><body><h1>Project order check</h1>"
            f"<p>As of {asof:%Y-%m-%d} | {len(orders)} orders | {len(issues)} issues. Synthetic demo data.</p>"
            f"<div class=note><b>Summary ({source}):</b> {escape(summary)}</div>"
            f"{_bars(by_rule, 'Issues by rule')}{_bars(issues['pm_name'].value_counts(), 'Issues by PM')}"
            f"{_bars(issues['country'].value_counts(), 'Issues by country')}"
            f"<h2>Weekly status by country</h2>{cs_html}"
            f"<h2>Time saved per PM per week</h2><div class=note>{escape(est)}</div>"
            f"<details><summary><h2 style='display:inline'>All issues ({len(issues)})</h2></summary><table>"
            f"<tr><th>Rule<th>Severity<th>PM<th>Country<th>What to fix</tr>{rows}</table></details></body></html>")


def write_all(orders, issues, rules, asof, out_dir: str | Path) -> dict:
    out = Path(out_dir)
    (out / "emails").mkdir(parents=True, exist_ok=True)
    issues.to_csv(out / "issues.csv", index=False)
    drafts = email_drafts(issues, asof)
    for pm, text in drafts.items():
        (out / "emails" / f"{pm.replace(' ', '_')}.md").write_text(text, encoding="utf-8")
    cs = country_summary(orders, issues, asof)
    summary, source = summarize(facts(orders, issues))
    est = estimate_text(time_saved(orders, issues))
    (out / "weekly_summary.md").write_text(
        f"# Weekly status summary ({asof:%Y-%m-%d})\n\n{summary}\n\n_Summary source: {source}._\n\n"
        f"```\n{cs.to_string(index=False)}\n```\n", encoding="utf-8")
    (out / "report.html").write_text(
        html_report(orders, issues, cs, summary, source, est, asof, {r["id"]: r["description"] for r in rules}), encoding="utf-8")
    return {"emails": len(drafts), "summary_source": source}
