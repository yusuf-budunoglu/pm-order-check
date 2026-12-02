import csv
import sys
from pathlib import Path

import pandas as pd
import pytest

from pmcheck import ai
from pmcheck.report import email_drafts, time_saved, write_all
from pmcheck.rules import load_orders, load_rules, run_rules

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import generate_data  # noqa: E402

ASOF = pd.Timestamp("2026-12-02")
RULES = load_rules()


def row(**kw) -> dict:
    base = dict(project_id="PRJ-1", wbs_element="E-1-01", pm_name="Ann Test", customer="Nord Retail Group",
                country="PL", order_value=1000.0, currency="PLN", po_number="4500123456",
                start_date=pd.Timestamp("2026-01-01"), end_date=pd.Timestamp("2027-01-01"), status="In Progress",
                pct_billed=40.0, pct_complete=50.0, last_update=pd.Timestamp("2026-11-25"),
                next_milestone=pd.Timestamp("2026-12-20"), incoterms="DAP", delivery_address="Testowa 1, Warszawa")
    return base | kw


def ids(*rows) -> list[str]:
    return sorted(run_rules(pd.DataFrame(rows), RULES, ASOF)["rule_id"])


def test_clean_row_has_no_issues():
    assert ids(row()) == []


@pytest.mark.parametrize("rule_id, bad", [
    ("R01", dict(po_number="")),
    ("R02", dict(end_date=pd.Timestamp("2025-12-01"))),
    ("R03", dict(pct_billed=60.0)),
    ("R04", dict(last_update=pd.Timestamp("2026-10-01"))),
    ("R05", dict(currency="EUR")),
    ("R06", dict(next_milestone=pd.Timestamp("2026-11-01"))),
    ("R08", dict(incoterms="")),
    ("R09", dict(delivery_address="")),
])
def test_each_rule_triggers_only_itself(rule_id, bad):
    assert ids(row(**bad)) == [rule_id]


def test_duplicate_wbs_flags_both_rows():
    assert ids(row(), row(project_id="PRJ-2")) == ["R07", "R07"]


def test_boundaries_do_not_flag():
    ok = row(last_update=pd.Timestamp("2026-11-02"), pct_billed=50.0, next_milestone=pd.Timestamp("2026-12-02"))
    assert ids(ok) == []  # exactly 30 days, billed == complete, milestone today


def test_closed_orders_skip_stale_and_milestone_rules():
    done = row(status="Completed", pct_complete=100.0, pct_billed=100.0, last_update=pd.Timestamp("2026-01-01"),
               next_milestone=pd.Timestamp("2026-02-01"))
    assert ids(done) == []


def test_bad_rules_file_rejected(tmp_path):
    f = tmp_path / "r.yaml"
    f.write_text("rules:\n  - {id: X, description: d, severity: urgent, field: f, check: missing, message: m}\n")
    with pytest.raises(ValueError):
        load_rules(f)


def test_generator_is_seeded_and_injects_every_issue_type(tmp_path):
    assert generate_data.generate() == generate_data.generate()
    f = tmp_path / "o.csv"
    with open(f, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, generate_data.FIELDS)
        w.writeheader()
        w.writerows(generate_data.generate())
    found = set(run_rules(load_orders(f), RULES, pd.Timestamp(generate_data.ASOF))["rule_id"])
    assert found == {r["id"] for r in RULES}


def test_outputs_written(tmp_path):
    orders = pd.DataFrame([row(), row(project_id="PRJ-2", wbs_element="E-2-01", pm_name="Bo Test", po_number="")])
    issues = run_rules(orders, RULES, ASOF)
    write_all(orders, issues, RULES, ASOF, tmp_path)
    assert (tmp_path / "issues.csv").exists() and (tmp_path / "weekly_summary.md").exists()
    assert (tmp_path / "emails" / "Bo_Test.md").exists() and not (tmp_path / "emails" / "Ann_Test.md").exists()
    html = (tmp_path / "report.html").read_text(encoding="utf-8")
    assert "http://" not in html and "https://" not in html and "<script" not in html  # fully self-contained
    assert "ESTIMATE" in html
    assert "PO number" in email_drafts(issues, ASOF)["Bo Test"]


def test_time_saved_is_arithmetic_on_stated_assumptions():
    orders = pd.DataFrame([row(pm_name="A"), row(pm_name="B", wbs_element="E-2")] * 5)
    t = time_saved(orders, pd.DataFrame({"x": range(10)}))
    assert t == {"manual_min": 5.0, "auto_min": 2.5, "saved_min": 2.5, "pms": 2}


FACTS = {"orders": 3, "issues": 2, "orders_with_issues": 2, "high": 1,
         "by_rule": {"R01": 2}, "by_pm": {"A": 2}, "by_country": {"PL": 2}}


def test_ai_default_is_template_and_offline(monkeypatch):
    monkeypatch.delenv("PMCHECK_LLM", raising=False)
    monkeypatch.setattr(ai.subprocess, "run", lambda *a, **k: pytest.fail("must not call a process"))
    text, source = ai.summarize(FACTS)
    assert source == "template" and "2 issues" in text


def test_ai_agy_call_shape_and_fallback(monkeypatch):
    monkeypatch.setenv("PMCHECK_LLM", "agy")
    seen = {}

    def fake(cmd, **kw):
        seen["cmd"] = cmd
        return type("R", (), {"returncode": 0, "stdout": "AI says hi\n"})()

    monkeypatch.setattr(ai.subprocess, "run", fake)
    assert ai.summarize(FACTS) == ("AI says hi", "agy")
    cmd = seen["cmd"]
    assert cmd[0].endswith("agy.exe") and cmd[1] == "-p" and "Do not use any tools" in cmd[2]
    assert cmd[3:] == ["--model", "gemini-4-hydrogen-medium"]

    def boom(*a, **k):
        raise FileNotFoundError

    monkeypatch.setattr(ai.subprocess, "run", boom)
    assert ai.summarize(FACTS)[1] == "template"


def test_norway_is_not_parsed_as_yaml_boolean():
    assert ids(row(country="NO", currency="NOK")) == []  # unquoted NO would become False in YAML 1.1
