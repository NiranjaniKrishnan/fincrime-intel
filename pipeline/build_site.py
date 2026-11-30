"""Build the public dashboard: site/index.html.

Privacy rule: no names of individuals or companies, and no AI summaries.
Only ALLOW-LISTED columns may appear on the public page; the build fails
closed if any extracted entity name appears in the rendered HTML.
"""
import html
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from plotly.offline import get_plotlyjs_version

from pipeline.db import connect

SITE_DIR = Path("site")
PUBLIC_DAYS = 30
REPO_URL = "https://github.com/NiranjaniKrishnan/fincrime-intel"

# ---------- Design system: one meaning per color ----------
RED, ORANGE, GREY, INDIGO = "#d64545", "#e8a33d", "#9aa5b1", "#4f46e5"
CATEGORY_COLORS = {
    "ML / TF charged": RED,
    "Sanctions / regulatory": ORANGE,
    "Other financial crime": GREY,
}
CATEGORY_ICONS = {
    "ML / TF charged": "🔴",
    "Sanctions / regulatory": "🟠",
    "Other financial crime": "⚪",
}
CATEGORY_SQL = """
    CASE
        WHEN money_laundering OR terrorist_financing THEN 'ML / TF charged'
        WHEN len(sanctions_regulatory_violations) > 0 THEN 'Sanctions / regulatory'
        ELSE 'Other financial crime'
    END
"""
IN_SCOPE = "FROM fct_enforcement_actions WHERE is_fincrime_in_scope"

con = connect(read_only=True)

# ---------- 1. Headline numbers ----------
total, first_date, ml_tf, penalties, median_penalty = con.execute(f"""
    SELECT count(*), min(action_date),
           count_if(money_laundering OR terrorist_financing),
           coalesce(sum(CASE WHEN evidence_valid THEN penalty_amount_usd END), 0),
           coalesce(median(CASE WHEN evidence_valid THEN penalty_amount_usd END), 0)
    {IN_SCOPE}
""").fetchone()

this_week, last_week = con.execute(f"""
    SELECT
        count_if(action_date >  current_date - INTERVAL 7 DAY),
        count_if(action_date <= current_date - INTERVAL 7 DAY
                 AND action_date > current_date - INTERVAL 14 DAY)
    {IN_SCOPE}
""").fetchone()

# ---------- 2. Chart data (aggregates only) ----------
daily = con.sql(f"""
    SELECT action_date, count(*) AS cases
    {IN_SCOPE} AND action_date > current_date - INTERVAL {PUBLIC_DAYS} DAY
    GROUP BY action_date ORDER BY action_date
""").df()

weekly = con.sql(f"""
    SELECT date_trunc('week', action_date) AS week,
           {CATEGORY_SQL} AS category,
           count(*) AS cases
    {IN_SCOPE}
    GROUP BY ALL ORDER BY week
""").df()

penalty_trend = con.sql(f"""
    SELECT action_date,
           sum(sum(CASE WHEN evidence_valid THEN penalty_amount_usd ELSE 0 END))
               OVER (ORDER BY action_date) AS cumulative_penalties
    {IN_SCOPE}
    GROUP BY action_date ORDER BY action_date
""").df()

predicates = con.sql("SELECT * FROM mart_ml_by_predicate").df()
predicates["label"] = "n = " + predicates["cases"].astype(str)

# ---------- 3. Recent cases: ALLOW-LISTED columns only ----------
recent = con.sql(f"""
    SELECT
        action_date, action_type, entity_type, predicate_offenses,
        money_laundering, terrorist_financing, sanctions_regulatory_violations,
        countries_involved,
        CASE WHEN evidence_valid THEN penalty_amount_usd END AS verified_penalty_usd,
        url,
        {CATEGORY_SQL} AS category
    {IN_SCOPE} AND action_date >= current_date - INTERVAL {PUBLIC_DAYS} DAY
    ORDER BY action_date DESC
""").df()

# ---------- 4. Names for the privacy check (never displayed) ----------
entity_names = [
    name for (name,) in con.execute(
        "SELECT DISTINCT entity_name FROM fct_enforcement_actions WHERE entity_name IS NOT NULL"
    ).fetchall()
    if len(name) >= 4
]
con.close()


# ---------- 5. Chart styling ----------
def style(fig, height=300):
    fig.update_layout(
        height=height,
        margin=dict(l=0, r=0, t=0, b=0),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Poppins, sans-serif", color="#6b7280", size=12),
        legend=dict(orientation="h", yanchor="top", y=-0.15, x=0, title_text=""),
        barcornerradius=6,
        bargap=0.35,
        hoverlabel=dict(bgcolor="white", font_family="Poppins, sans-serif"),
    )
    fig.update_xaxes(showgrid=False, title_text="", linecolor="#e5e7eb")
    fig.update_yaxes(gridcolor="#f1f3f7", title_text="", zeroline=False)
    return fig


def to_div(fig):
    return fig.to_html(full_html=False, include_plotlyjs=False,
                       config={"displayModeBar": False})


# Weekly stacked bars
fig_weekly = px.bar(weekly, x="week", y="cases", color="category",
                    color_discrete_map=CATEGORY_COLORS,
                    category_orders={"category": list(CATEGORY_COLORS)})
chart_weekly = to_div(style(fig_weekly, 320))

# Donut: share with ML/TF charges
share = ml_tf / total * 100 if total else 0
fig_donut = go.Figure(go.Pie(
    values=[ml_tf, total - ml_tf], hole=0.78, sort=False,
    marker=dict(colors=[RED, "#eef0f4"]), textinfo="none", hoverinfo="skip"))
fig_donut.add_annotation(text=f"<b>{share:.0f}%</b>", showarrow=False,
                         font=dict(size=34, color="#111827"))
fig_donut.update_layout(showlegend=False)
chart_donut = to_div(style(fig_donut, 220))

# Smooth area: cumulative verified penalties
fig_area = px.area(penalty_trend, x="action_date", y="cumulative_penalties", line_shape="spline")
fig_area.update_traces(line_color=INDIGO, fillcolor="rgba(79,70,229,0.15)")
fig_area.update_yaxes(tickprefix="$")
chart_area = to_div(style(fig_area, 220))

# Predicates
fig_pred = px.bar(predicates.sort_values("cases"), x="cases", y="predicate", orientation="h")
fig_pred.update_traces(marker_color=INDIGO)
chart_predicates = to_div(style(fig_pred, 280))

# ML charge rate by predicate, with sample sizes
fig_ml = px.bar(predicates, x="predicate", y="ml_charge_rate_pct", text="label")
fig_ml.update_traces(marker_color=RED, textposition="outside")
fig_ml.update_yaxes(ticksuffix="%", range=[0, 115])
chart_ml_rate = to_div(style(fig_ml, 280))

# Sparkline for the KPI card
fig_spark = px.bar(daily, x="action_date", y="cases")
fig_spark.update_traces(marker_color=INDIGO)
style(fig_spark, 70)
fig_spark.update_xaxes(visible=False)
fig_spark.update_yaxes(visible=False)
fig_spark.update_layout(bargap=0.3, barcornerradius=3)
chart_spark = to_div(fig_spark)


# ---------- 6. Text helpers ----------
def trend(this, last):
    if last == 0:
        return f'<span class="trend">{this} in the last 7 days</span>'
    change = (this - last) / last * 100
    arrow = "↑" if change >= 0 else "↓"
    return f'<span class="trend">{arrow} {abs(change):.0f}% vs prior week</span>'


def typology(row):
    parts = list(row.predicate_offenses)
    if row.money_laundering:
        parts.append("ML charged")
    if row.terrorist_financing:
        parts.append("TF charged")
    parts += list(row.sanctions_regulatory_violations)
    return " · ".join(parts)

def entity_label(value):
    return "organization" if value == "other" else value


def action_label(value):
    return "Other action" if value == "other" else value.capitalize()

def money(value):
    return f"${value:,.0f}" if pd.notna(value) else "—"


feed_items = [f"""
  <a class="feed-item" href="{html.escape(r.url)}" target="_blank" rel="noopener">
    <div class="feed-icon"><span class="dot" style="background:{CATEGORY_COLORS[r.category]}"></span></div>
    <div>
      <div class="feed-title">{html.escape(r.action_type.capitalize())} · {html.escape(r.entity_type)}</div>
      <div class="feed-sub">{html.escape(typology(r))} · {pd.Timestamp(r.action_date):%b %d}</div>
    </div>
  </a>""" for r in recent.head(6).itertuples()]

rows = [f"""
  <tr>
    <td>{pd.Timestamp(r.action_date):%Y-%m-%d}</td>
    <td>{html.escape(r.action_type)}</td>
    <td>{html.escape(r.entity_type)}</td>
    <td>{html.escape(typology(r))}</td>
    <td>{html.escape(", ".join(r.countries_involved)) or "—"}</td>
    <td>{money(r.verified_penalty_usd)}</td>
    <td><a href="{html.escape(r.url)}" target="_blank" rel="noopener">DOJ release</a></td>
  </tr>""" for r in recent.itertuples()]

if not rows:
    rows = ['<tr><td colspan="7">No in-scope actions in this period.</td></tr>']


# ---------- 7. Page ----------
CSS = """
* { box-sizing: border-box; }
body { margin: 0; font-family: Poppins, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
       color: #374151; background: #f6f7fb; }
a { color: #4f46e5; }
.layout { display: grid; grid-template-columns: 240px 1fr; min-height: 100vh; }

.sidebar { background: #14123b; color: #c7c9e8; padding: 32px 20px; position: sticky; top: 0; height: 100vh; }
.brand { color: #fff; font-weight: 600; font-size: 19px; margin-bottom: 32px; }
.brand span { color: #8b85ff; }
.sidebar nav a { display: block; color: #c7c9e8; text-decoration: none; padding: 10px 12px;
                 border-radius: 8px; margin: 4px 0; font-size: 15px; }
.sidebar nav a:hover { background: rgba(255,255,255,0.08); color: #fff; }
.sidebar .updated { position: absolute; bottom: 24px; left: 20px; right: 20px; font-size: 12px; color: #8f92b8; }

main { padding: 32px 40px; }
h1 { margin: 0; font-size: 26px; color: #111827; font-weight: 600; }
.sub { color: #6b7280; margin: 6px 0 20px; }
.note { background: #fff8e1; border: 1px solid #f3dfa0; border-radius: 10px; padding: 12px 16px;
        font-size: 14px; margin-bottom: 24px; }

.card { background: #fff; border-radius: 14px; padding: 20px;
        box-shadow: 0 1px 3px rgba(16,24,40,0.06), 0 1px 2px rgba(16,24,40,0.04); }
.card h3 { margin: 0 0 14px; font-size: 15px; font-weight: 600; color: #111827; }
.card .hint { font-size: 12px; color: #9ca3af; font-weight: 400; margin-left: 6px; }

.kpis { display: grid; grid-template-columns: repeat(4, 1fr); gap: 20px; margin-bottom: 20px; }
.kpi { display: flex; justify-content: space-between; align-items: flex-end; gap: 12px; }
.kpi .value { font-size: 30px; font-weight: 600; color: #111827; line-height: 1.1; }
.kpi .label { font-size: 14px; color: #6b7280; margin: 4px 0 14px; }
.kpi .icon { width: 52px; height: 52px; border-radius: 12px; display: grid; place-items: center;
             font-size: 24px; flex-shrink: 0; }
.trend { font-size: 13px; color: #4f46e5; font-weight: 500; }

.row { display: grid; gap: 20px; margin-bottom: 20px; }
.row.main { grid-template-columns: 2fr 1fr; }
.row.halves { grid-template-columns: 1fr 1fr; }

.feed-item { display: flex; gap: 14px; align-items: center; padding: 10px 0; text-decoration: none;
             border-bottom: 1px solid #f1f3f7; }
.feed-item:last-child { border-bottom: none; }
.feed-icon { width: 40px; height: 40px; border-radius: 10px; background: #f6f7fb; display: grid;
             place-items: center; font-size: 16px; flex-shrink: 0;
             box-shadow: 0 1px 2px rgba(16,24,40,0.08); }
.feed-title { color: #111827; font-weight: 500; font-size: 14px; }
.feed-sub { color: #6b7280; font-size: 12px; margin-top: 2px; }
.dot { width: 12px; height: 12px; border-radius: 50%; }
table { width: 100%; border-collapse: collapse; font-size: 14px; }
th { text-align: left; font-weight: 500; color: #6b7280; padding: 10px 8px; border-bottom: 1px solid #e5e7eb; }
td { padding: 10px 8px; border-bottom: 1px solid #f1f3f7; vertical-align: top; }

footer { color: #6b7280; font-size: 13px; margin-top: 28px; line-height: 1.6; }

@media (max-width: 1000px) {
  .layout { grid-template-columns: 1fr; }
  .sidebar { position: static; height: auto; }
  .sidebar .updated { position: static; margin-top: 16px; }
  .kpis { grid-template-columns: 1fr 1fr; }
  .row.main, .row.halves { grid-template-columns: 1fr; }
  main { padding: 24px 16px; }
}
"""

updated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

page = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>FinCrime Enforcement Intelligence</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link href="https://fonts.googleapis.com/css2?family=Poppins:wght@400;500;600&display=swap" rel="stylesheet">
  <script src="https://cdn.plot.ly/plotly-{get_plotlyjs_version()}.min.js"></script>
  <style>{CSS}</style>
</head>
<body>
<div class="layout">

  <aside class="sidebar">
    <div class="brand">FinCrime <span>Intel</span></div>
    <nav>
      <a href="#overview">Overview</a>
      <a href="#trends">Trends</a>
      <a href="#latest">Latest actions</a>
      <a href="{REPO_URL}" target="_blank" rel="noopener">Methodology</a>
    </nav>
    <div class="updated">Updated {updated}<br>Source: U.S. DOJ press releases</div>
  </aside>

  <main>
    <h1 id="overview">FinCrime Enforcement Intelligence</h1>
    <p class="sub">U.S. Department of Justice financial crime enforcement actions, classified daily by an LLM pipeline.</p>
    <div class="note">Data collection began {first_date}. Trends are early and percentages rest on small
      numbers. <a href="{REPO_URL}">How this works and how accuracy was measured</a>.</div>

    <div class="kpis">
      <div class="card kpi">
        <div><div class="value">{total}</div><div class="label">In-scope enforcement actions</div>
          {trend(this_week, last_week)}</div>
        <div class="icon" style="background:#eef2ff">⚖️</div>
      </div>
      <div class="card kpi">
        <div><div class="value">{ml_tf}</div><div class="label">With ML / TF charges</div>
          <span class="trend">{share:.0f}% of in-scope actions</span></div>
        <div class="icon" style="background:#fdecec">💸</div>
      </div>
      <div class="card kpi">
        <div><div class="value">${penalties:,.0f}</div><div class="label">Verified penalties</div>
          <span class="trend">checked against source text</span></div>
        <div class="icon" style="background:#ecfdf3">💵</div>
      </div>
      <div class="card">
        <div class="kpi"><div><div class="value">{this_week}</div>
          <div class="label" style="margin-bottom:4px">Actions, last 7 days</div></div></div>
        {chart_spark}
      </div>
    </div>

    <div class="row main" id="trends">
      <div class="card"><h3>Weekly enforcement actions</h3>{chart_weekly}</div>
      <div class="card" id="latest"><h3>Latest actions</h3>{"".join(feed_items) or "No recent actions."}</div>
    </div>

    <div class="row halves">
      <div class="card"><h3>Share with an ML / TF charge</h3>{chart_donut}</div>
      <div class="card"><h3>Cumulative verified penalties</h3>{chart_area}</div>
    </div>

    <div class="row halves">
      <div class="card"><h3>Cases by predicate offense</h3>{chart_predicates}</div>
      <div class="card"><h3>ML charge rate by predicate <span class="hint">n = cases behind each bar</span></h3>{chart_ml_rate}</div>
    </div>

    <div class="card">
      <h3>Last {PUBLIC_DAYS} days</h3>
      <table>
        <thead><tr><th>Date</th><th>Action</th><th>Entity type</th><th>Typology</th>
          <th>Countries</th><th>Verified penalty</th><th>Source</th></tr></thead>
        <tbody>{"".join(rows)}</tbody>
      </table>
    </div>

    <footer>
      Classifications are produced by an LLM (Claude) and validated where noted; they may contain errors,
      so verify against the linked release. Indictments and charges are allegations; all defendants are
      presumed innocent until proven guilty. To protect privacy, this page does not display the names of
      individuals or companies. Not legal advice.<br>
      Built by Niranjani Anantha Krishnan · <a href="{REPO_URL}">Code on GitHub</a>
    </footer>
  </main>
</div>
</body>
</html>"""


# ---------- 8. Privacy check: fail closed ----------
leaked = [name for name in entity_names if name.lower() in page.lower()]
if leaked:
    raise SystemExit(f"PRIVACY CHECK FAILED: {len(leaked)} entity name(s) found in the page. Not saved.")

SITE_DIR.mkdir(exist_ok=True)
(SITE_DIR / "index.html").write_text(page, encoding="utf-8")
print(f"Wrote {SITE_DIR / 'index.html'}  ({len(recent)} recent cases, privacy check passed)")