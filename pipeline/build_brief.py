import sys
from datetime import date
from pathlib import Path
from pipeline.db import connect
import duckdb

con = connect(read_only=True)


def fetch_dicts(sql, params=None):
    """Run a query and return each row as a dictionary: {column_name: value}."""
    cursor = con.execute(sql, params or [])
    columns = [col[0] for col in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


# ---------- 1. Which day? ----------
if len(sys.argv) > 1:
    brief_date = date.fromisoformat(sys.argv[1])
else:
    brief_date = con.execute(
        "SELECT max(action_date) FROM fct_enforcement_actions"
    ).fetchone()[0]

# ---------- 2. That day's in-scope cases ----------
cases = fetch_dicts("""
    SELECT entity_name, action_type, predicate_offenses, countries_involved,
           money_laundering, terrorist_financing, sanctions_regulatory_violations,
           penalty_amount_usd, evidence_valid, summary, url, times_published
    FROM fct_enforcement_actions
    WHERE action_date = ? AND is_fincrime_in_scope
    ORDER BY penalty_amount_usd DESC NULLS LAST
""", [brief_date])

# ---------- 3. What we left out (transparency) ----------
not_cases, out_of_scope = con.execute("""
    SELECT
        (SELECT count(*) FROM int_cases
         WHERE action_date = ? AND NOT is_enforcement_action),
        (SELECT count(*) FROM fct_enforcement_actions
         WHERE action_date = ? AND NOT is_fincrime_in_scope)
""", [brief_date, brief_date]).fetchone()

schema_version, model = con.execute("""
    SELECT any_value(schema_version), any_value(extraction_model)
    FROM fct_enforcement_actions
""").fetchone()

con.close()

# ---------- 4. Sort cases into sections ----------
ml_tf_cases = [c for c in cases if c["money_laundering"] or c["terrorist_financing"]]
sanctions_cases = [c for c in cases
                   if c["sanctions_regulatory_violations"] and c not in ml_tf_cases]
other_cases = [c for c in cases if c not in ml_tf_cases and c not in sanctions_cases]

verified_penalties = sum(c["penalty_amount_usd"] for c in cases
                         if c["penalty_amount_usd"] is not None and c["evidence_valid"])


# ---------- 5. How one case is written ----------
def format_case(c):
    tags = list(c["predicate_offenses"])
    if c["money_laundering"]:
        tags.append("ML charged")
    if c["terrorist_financing"]:
        tags.append("TF charged")
    tags += c["sanctions_regulatory_violations"]

    lines = [f"### {c['entity_name']}: {c['action_type']}",
             f"- **Typology:** {' · '.join(tags)}"]
    if c["countries_involved"]:
        lines.append(f"- **Countries:** {', '.join(c['countries_involved'])}")
    if c["penalty_amount_usd"] is not None:
        penalty = f"${c['penalty_amount_usd']:,.0f}"
        if not c["evidence_valid"]:
            penalty += " ⚠️ *not verified against source*"
        lines.append(f"- **Penalty:** {penalty}")

    lines.append(f"- **Summary (AI-generated):** {c['summary']}")

    source = f"- **Source:** [Read the release]({c['url']})"
    if c["times_published"] > 1:
        source += f" · announced by {c['times_published']} offices"
    lines.append(source)

    return "\n".join(lines)


def section(title, section_cases):
    if not section_cases:
        return []
    return [f"## {title}", ""] + [format_case(c) + "\n" for c in section_cases]


# ---------- 6. Assemble the brief ----------
lines = [
    f"# FinCrime Daily Brief: {brief_date}",
    "",
    "## At a glance",
    f"- **{len(cases)}** in-scope enforcement actions",
    f"- **{len(ml_tf_cases)}** with money laundering / terrorist financing charges",
    f"- **{len(sanctions_cases)}** sanctions / regulatory cases",
    f"- **${verified_penalties:,.0f}** in verified penalties",
    "",
]
lines += section("🔴 Money laundering & terrorist financing charges", ml_tf_cases)
lines += section("🟠 Sanctions & regulatory", sanctions_cases)
lines += section("⚪ Other financial crime", other_cases)

if not cases:
    lines.append("*No in-scope enforcement actions for this date.*")

lines += [
    "---",
    f"*Excluded: {not_cases} releases that were not enforcement actions, "
    f"{out_of_scope} cases outside financial crime.*  ",
    f"*Source: U.S. DOJ press releases. Extracted with {model}, schema {schema_version}. "
    "Penalties are checked against the source text; summaries are AI-generated, "
    "so verify against the release before relying on them.*",
    "*Indictments and charges are allegations. All defendants are presumed innocent "
    "until proven guilty.*  ",
]

# ---------- 7. Save it ----------
Path("briefs").mkdir(exist_ok=True)
output = Path("briefs") / f"brief_{brief_date}.md"
output.write_text("\n".join(lines))
print(f"Wrote {output}  ({len(cases)} cases)")