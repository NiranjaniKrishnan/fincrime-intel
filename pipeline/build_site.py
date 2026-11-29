"""Build the public dashboard: site/index.html.

Privacy rule: no names of individuals or companies, and no AI summaries.
Only the ALLOW-LISTED columns below may appear on the public page.
"""
import html
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import plotly.express as px

from pipeline.db import connect

SITE_DIR = Path("site")
PUBLIC_DAYS = 30
REPO_URL = "https://github.com/NiranjaniKrishnan/fincrime-intel"

con = connect(read_only=True)

# ---------- 1. Headline numbers ----------
total, first_date, ml_tf, penalties = con.execute("""
    SELECT
        count(*),
        min(action_date),
        count_if(money_laundering OR terrorist_financing),
        coalesce(sum(CASE WHEN evidence_valid THEN penalty_amount_usd END), 0)
    FROM fct_enforcement_actions
    WHERE is_fincrime_in_scope
""").fetchone()

# ---------- 2. Chart data (aggregates only) ----------
daily = con.sql("""
    SELECT
        action_date,
        CASE
            WHEN money_laundering OR terrorist_financing THEN 'ML / TF charged'
            WHEN len(sanctions_regulatory_violations) > 0 THEN 'Sanctions / regulatory'
            ELSE 'Other financial crime'
        END AS category,
        count(*) AS cases
    FROM fct_enforcement_actions
    WHERE is_fincrime_in_scope
    GROUP BY ALL
    ORDER BY action_date
""").df()

predicates = con.sql("SELECT * FROM mart_ml_by_predicate").df()
predicates["label"] = "n = " + predicates["cases"].astype(str)

actions = con.sql("""
    SELECT action_type, count(*) AS cases
    FROM fct_enforcement_actions
    WHERE is_fincrime_in_scope
    GROUP BY action_type
    ORDER BY cases DESC
""").df()

# ---------- 3. Recent cases: ALLOW-LISTED columns only ----------
recent = con.sql(f"""
    SELECT
        action_date,
        action_type,
        entity_type,
        predicate_offenses,
        money_laundering,
        terrorist_financing,
        sanctions_regulatory_violations,
        countries_involved,
        CASE WHEN evidence_valid THEN penalty_amount_usd END AS verified_penalty_usd,
        url
    FROM fct_enforcement_actions
    WHERE is_fincrime_in_scope
      AND action_date >= current_date - INTERVAL {PUBLIC_DAYS} DAY
    ORDER BY action_date DESC
""").df()

# ---------- 4. Names to check for (used ONLY by the privacy check, never displayed) ----------
entity_names = [
    name for (name,) in con.execute(
        "SELECT DISTINCT entity_name FROM fct_enforcement_actions WHERE entity_name IS NOT NULL"
    ).fetchall()
    if len(name) >= 4
]

con.close()


# ---------- 5. Charts ----------
def chart(fig, first=False):
    fig.update_layout(margin=dict(l=10, r=10, t=50, b=10), height=360)
    # Load the plotly library once (with the first chart), not four times
    return fig.to_html(full_html=False, include_plotlyjs="cdn" if first else False)


chart_daily = chart(px.bar(daily, x="action_date", y="cases", color="category",
                           title="In-scope enforcement actions per day"), first=True)
chart_predicates = chart(px.bar(predicates, x="cases", y="predicate", orientation="h",
                                title="Cases by predicate offense"))
chart_ml_rate = chart(px.bar(predicates, x="predicate", y="ml_charge_rate_pct", text="label",
                             title="Share of cases with a money laundering charge (%)"))
chart_actions = chart(px.bar(actions, x="action_type", y="cases",
                             title="Cases by action type"))


# ---------- 6. The recent-cases table ----------
def typology(row):
    parts = list(row.predicate_offenses)
    if row.money_laundering:
        parts.append("ML charged")
    if row.terrorist_financing:
        parts.append("TF charged")
    parts += list(row.sanctions_regulatory_violations)
    return " · ".join(parts)


def money(value):
    return f"${value:,.0f}" if pd.notna(value) else "—"


rows = []
for r in recent.itertuples():
    rows.append(f"""
      <tr>
        <td>{pd.Timestamp(r.action_date):%Y-%m-%d}</td>
        <td>{html.escape(r.action_type)}</td>
        <td>{html.escape(r.entity_type)}</td>
        <td>{html.escape(typology(r))}</td>
        <td>{html.escape(", ".join(r.countries_involved)) or "—"}</td>
        <td>{money(r.verified_penalty_usd)}</td>
        <td><a href="{html.escape(r.url)}" target="_blank" rel="noopener">DOJ release</a></td>
      </tr>""")

if not rows:
    rows = ['<tr><td colspan="7">No in-scope actions in this period.</td></tr>']


# ---------- 7. The page ----------
CSS = """
body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
       max-width: 1100px; margin: 0 auto; padding: 24px; color: #1f2933; background: #fafafa; }
h1 { margin-bottom: 4px; }
.sub { color: #52606d; margin-top: 0; }
.note { background: #fff8e1; border: 1px solid #f0d78c; border-radius: 8px; padding: 12px; font-size: 14px; }
.kpis { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin: 24px 0; }
.kpi { background: #fff; border: 1px solid #e4e7eb; border-radius: 8px; padding: 16px; }
.kpi .value { font-size: 28px; font-weight: 600; }
.kpi .label { color: #52606d; font-size: 14px; }
.charts { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
.card { background: #fff; border: 1px solid #e4e7eb; border-radius: 8px; padding: 8px; }
table { width: 100%; border-collapse: collapse; background: #fff; font-size: 14px; }
th, td { text-align: left; padding: 8px; border-bottom: 1px solid #e4e7eb; vertical-align: top; }
footer { color: #52606d; font-size: 13px; margin-top: 32px; border-top: 1px solid #e4e7eb; padding-top: 16px; }
@media (max-width: 800px) { .kpis { grid-template-columns: 1fr 1fr; } .charts { grid-template-columns: 1fr; } }
"""

updated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

page = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>FinCrime Enforcement Intelligence</title>
  <style>{CSS}</style>
</head>
<body>
  <h1>FinCrime Enforcement Intelligence</h1>
  <p class="sub">U.S. Department of Justice financial crime enforcement actions, classified daily
     by an LLM pipeline. Updated {updated}.</p>

  <div class="note">Data collection began {first_date}. Trends are early and percentages rest on
     small numbers. <a href="{REPO_URL}">How this works and how accuracy was measured</a>.</div>

  <div class="kpis">
    <div class="kpi"><div class="value">{total}</div><div class="label">In-scope enforcement actions</div></div>
    <div class="kpi"><div class="value">{ml_tf}</div><div class="label">With ML / TF charges</div></div>
    <div class="kpi"><div class="value">{(ml_tf / total * 100 if total else 0):.0f}%</div><div class="label">Share with ML / TF charges</div></div>
    <div class="kpi"><div class="value">${penalties:,.0f}</div><div class="label">Penalties verified against source text</div></div>
  </div>

  <h2>Trends</h2>
  <div class="charts">
    <div class="card">{chart_daily}</div>
    <div class="card">{chart_predicates}</div>
    <div class="card">{chart_ml_rate}</div>
    <div class="card">{chart_actions}</div>
  </div>

  <h2>Last {PUBLIC_DAYS} days</h2>
  <table>
    <thead><tr><th>Date</th><th>Action</th><th>Entity type</th><th>Typology</th>
      <th>Countries</th><th>Verified penalty</th><th>Source</th></tr></thead>
    <tbody>{"".join(rows)}</tbody>
  </table>

  <footer>
    Source: public U.S. Department of Justice press releases. Classifications are produced by an
    LLM (Claude) and validated where noted; they may contain errors, so verify against the linked
    release. Indictments and charges are allegations; all defendants are presumed innocent until
    proven guilty. To protect privacy, this page does not display the names of individuals or
    companies. Not legal advice.<br>
    Built by Niranjani Anantha Krishnan · <a href="{REPO_URL}">Code on GitHub</a>
  </footer>
</body>
</html>"""


# ---------- 8. Privacy check: fail closed ----------
leaked = [name for name in entity_names if name.lower() in page.lower()]
if leaked:
    raise SystemExit(f"PRIVACY CHECK FAILED: {len(leaked)} entity name(s) found in the page. Not saved.")

SITE_DIR.mkdir(exist_ok=True)
(SITE_DIR / "index.html").write_text(page, encoding="utf-8")
print(f"Wrote {SITE_DIR / 'index.html'}  ({len(recent)} recent cases, privacy check passed)")