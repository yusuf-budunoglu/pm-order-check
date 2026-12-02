"""Generate a SYNTHETIC SAP-like project order export (seeded, reproducible).

All names, customers and addresses are invented. Values are random. Nothing here comes
from SAP or from any real company. Issues are injected at fixed rates so the checker has
something to find.

    python scripts/generate_data.py            # writes data/project_orders.csv
"""
from __future__ import annotations

import csv
import random
from datetime import date, timedelta
from pathlib import Path

ASOF = date(2026, 12, 2)   # the "export date" the data is built around
N_ROWS = 300
SEED = 42

PMS = ["Anna Kowalczyk", "Jonas Petrauskas", "Liga Ozola", "Mart Tamm", "Mikko Lahtinen",
       "Erik Lindqvist", "Ingrid Haugen", "Mads Nielsen", "Katarzyna Zielinska", "Tomas Kazlauskas"]
COUNTRY_W = {"PL": 28, "LT": 10, "LV": 8, "EE": 8, "FI": 16, "SE": 14, "NO": 10, "DK": 6}
CURRENCY = {"PL": "PLN", "LT": "EUR", "LV": "EUR", "EE": "EUR", "FI": "EUR", "SE": "SEK", "NO": "NOK", "DK": "DKK"}
SCALE = {"PLN": 4.3, "EUR": 1.0, "SEK": 11.0, "NOK": 11.5, "DKK": 7.45}  # rough, only to make amounts plausible
CITIES = {"PL": ["Warszawa", "Gdansk", "Krakow", "Poznan"], "LT": ["Vilnius", "Kaunas"], "LV": ["Riga", "Liepaja"],
          "EE": ["Tallinn", "Tartu"], "FI": ["Helsinki", "Tampere", "Oulu"], "SE": ["Stockholm", "Goteborg", "Malmo"],
          "NO": ["Oslo", "Bergen", "Trondheim"], "DK": ["Kobenhavn", "Aarhus"]}
CUST_A = ["Nord", "Baltic", "Aurora", "Fjord", "Vistula", "Lumen", "Polar", "Amber", "Kaleva", "Skagen"]
CUST_B = ["Logistics", "Retail Group", "Property", "Municipal Services", "Hospital Trust", "Industrial", "Transit", "Campus"]
STREETS = ["Testowa", "Probnu", "Parauga", "Proovi", "Esimerkki", "Provgatan", "Prøveveien", "Eksempelvej"]
STATUS_W = {"Open": 35, "In Progress": 35, "Completed": 15, "On Hold": 10, "Cancelled": 5}
INCOTERMS = ["DAP", "DDP", "EXW", "FCA", "CPT"]
FIELDS = ["project_id", "wbs_element", "pm_name", "customer", "country", "order_value", "currency", "po_number",
          "start_date", "end_date", "status", "pct_billed", "pct_complete", "last_update", "next_milestone",
          "incoterms", "delivery_address"]


def generate(seed: int = SEED, n: int = N_ROWS, asof: date = ASOF) -> list[dict]:
    """Return `n` order rows, with issues injected at fixed probabilities."""
    r = random.Random(seed)
    rows: list[dict] = []
    for i in range(n):
        country = r.choices(list(COUNTRY_W), list(COUNTRY_W.values()))[0]
        cur = CURRENCY[country]
        status = r.choices(list(STATUS_W), list(STATUS_W.values()))[0]
        start = asof - timedelta(days=r.randint(-60, 400))
        end = start + timedelta(days=r.randint(60, 500))
        done = 100 if status == "Completed" else (r.randrange(0, 40, 5) if status == "Cancelled" else r.randrange(5, 100, 5))
        billed = max(0, done - r.choice([0, 0, 5, 10, 20]))
        is_open = status in ("Open", "In Progress", "On Hold")
        num = 100000 + i
        row = {
            "project_id": f"PRJ-{num}", "wbs_element": f"E-{num}-{r.randint(1, 4):02d}",
            "pm_name": r.choice(PMS), "customer": f"{r.choice(CUST_A)} {r.choice(CUST_B)}",
            "country": country, "order_value": round(r.lognormvariate(11.5, 0.9) * SCALE[cur] / 100) * 100,
            "currency": cur, "po_number": f"4500{r.randint(100000, 999999)}",
            "start_date": start, "end_date": end, "status": status, "pct_billed": billed, "pct_complete": done,
            "last_update": asof - timedelta(days=r.randint(0, 25 if is_open else 90)),
            "next_milestone": asof + timedelta(days=r.randint(3, 60)) if is_open else "",
            "incoterms": r.choice(INCOTERMS),
            "delivery_address": f"{r.choice(STREETS)} {r.randint(1, 120)}, {r.choice(CITIES[country])}",
        }
        # injected issues, independent probabilities
        if r.random() < 0.05: row["po_number"] = ""
        if r.random() < 0.03: row["end_date"] = start - timedelta(days=r.randint(1, 90))
        if r.random() < 0.05: row["pct_billed"] = min(100, done + r.choice([10, 20, 30])) if done < 100 else 100
        if r.random() < 0.08 and is_open: row["last_update"] = asof - timedelta(days=r.randint(31, 120))
        if r.random() < 0.04: row["currency"] = r.choice([c for c in SCALE if c != cur])
        if r.random() < 0.06 and is_open: row["next_milestone"] = asof - timedelta(days=r.randint(1, 45))
        if r.random() < 0.03 and rows: row["wbs_element"] = r.choice(rows)["wbs_element"]
        if r.random() < 0.03: row["incoterms"] = ""
        if r.random() < 0.02: row["delivery_address"] = ""
        rows.append(row)
    return rows


if __name__ == "__main__":
    out = Path(__file__).resolve().parent.parent / "data" / "project_orders.csv"
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows(generate())
    print(f"wrote {N_ROWS} synthetic rows to {out}")
