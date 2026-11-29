# FinCrime Enforcement Intelligence

![Daily pipeline](https://github.com/NiranjaniKrishnan/fincrime-intel/actions/workflows/daily.yml/badge.svg)

An automated pipeline that reads U.S. Department of Justice enforcement press releases every morning, uses an LLM to turn them into structured financial crime data, and produces a daily compliance brief plus analysis tables. Built by a CAMS-certified financial crime analyst to answer a practical question: **what is being prosecuted, how, and where are money laundering charges being brought?**

---

## Why this exists

Compliance and FIU teams track enforcement actions to spot emerging typologies, benchmark controls, and brief stakeholders. Most of that work is manual: reading press releases, judging relevance, and noting what happened.

The DOJ publishes thousands of press releases a year across every kind of crime. Most are not financial crime, and the ones that are arrive as unstructured prose. You can't `GROUP BY` a paragraph.

This project automates the first pass: it filters, reads, classifies and validates, so an analyst starts the day with a structured brief instead of a search page.

## What it does

- **Ingests** new DOJ press releases daily
- **Filters** them with a cheap keyword pre-filter (high recall), then lets the LLM decide relevance (high precision)
- **Extracts** a structured record per case with Claude, using a schema designed around how AML investigators think (see *Domain model*)
- **Validates** key claims (penalty amounts, money laundering and terrorist financing charges) against verbatim quotes from the source text
- **Deduplicates** cases cross-posted by multiple U.S. Attorney's Offices
- **Models** the results in dbt into a case-level fact table and analysis marts, with 19 automated data tests
- **Publishes** a daily brief, money laundering and terrorist financing charges first

## Sample output

```
# FinCrime Daily Brief: 2026-11-24

## At a glance
- **2** in-scope enforcement actions
- **0** with money laundering / terrorist financing charges
- **0** sanctions / regulatory cases
- **$0** in verified penalties

## ⚪ Other financial crime

### John Tremaine Carter and Faruq Amir Khalil: indictment
- **Typology:** fraud
- **Summary (AI-generated):** Two Augusta-area men were arraigned in U.S. district court on charges including bank fraud, aggravated identity theft, possession of stolen mail and mail keys, and firearms offenses, and both pleaded not guilty. The allegations involve a mail theft scheme in which stolen checks and personal information were used to deposit counterfeit or altered checks and withdraw funds, causing losses to banks and individual victims.
- **Source:** [Read the release](https://www.justice.gov/usao-sdga/pr/two-augusta-area-men-have-been-arraigned-identity-theft-possessing-stolen-mail-and)

### Corey William Souther: guilty plea
- **Typology:** fraud
- **Summary (AI-generated):** Biloxi resident Corey William Souther pleaded guilty to one count of tax evasion after underreporting his 2015 taxable income by over $400,000 and causing a tax loss of at least $661,250 through a false return he provided to his preparer. He is scheduled to be sentenced on March 31, 2027, and faces a maximum of five years in prison and a fine of up to $250,000, but no penalty has been ordered yet.
- **Source:** [Read the release](https://www.justice.gov/usao-sdms/pr/biloxi-man-convicted-tax-evasion)

```

## Architecture

```mermaid
flowchart LR
    A[DOJ press release API] -->|ingest_doj| B[(raw_doj_press_releases)]
    B -->|dbt staging| C[Keyword pre-filter<br/>word-boundary regex]
    C -->|extract_all| D[Claude structured outputs<br/>schema v2.3]
    D --> E[(raw_extractions<br/>cached per release + schema version)]
    E -->|dbt| F[stg_extractions<br/>typed columns]
    F --> G[int_cases<br/>case-level dedupe]
    G --> H[fct_enforcement_actions]
    H --> I[mart_ml_by_predicate]
    H -->|build_brief| J[Daily brief]
```

| Layer | Tooling |
|---|---|
| Ingestion & orchestration | Python, `requests` |
| Storage | DuckDB on MotherDuck (cloud) |
| Transformation & tests | dbt (staging → intermediate → marts) |
| Extraction | Claude API (`claude-haiku-5-5`), JSON-schema structured outputs |
| Scheduling | GitHub Actions (daily cron), secrets for credentials |

## Domain model: three layers

Each case is described the way an investigator would describe it:

| Layer | Question | Fields |
|---|---|---|
| **1. Predicate offense** | What was the underlying crime? | `predicate_offenses`: fraud, drug trafficking, human trafficking & migrant smuggling, corruption & bribery, cyber-enabled crime, organized crime & racketeering, other. Classified by **typology (conduct)**, not by the statute charged |
| **2. ML / TF overlay** | Were money laundering or terrorist financing charges brought? | `money_laundering`, `terrorist_financing`, flagged **only on a charge, plea or conviction**, each backed by a verbatim evidence quote |
| **3. Sanctions & regulatory** | Did sanctions or AML program obligations fail? | `sanctions_regulatory_violations`, `control_failures` |

A few rules that encode compliance judgment:
- **Penalties count only fines, civil money penalties and forfeiture actually ordered or agreed.** Restitution, special assessments, prison time and statutory maximums ("faces up to…") are excluded.
- **Kickbacks to public officials are corruption; private-party kickbacks (e.g. healthcare billing) are fraud.**
- **Campaign announcements and roundup releases are not cases**, even when they cite example prosecutions, to avoid double counting cases that also have standalone releases.
- **Facts are separated from generated text.** Extracted fields are validated and analyzed; the 2-sentence summary is labeled AI-generated and never aggregated.

The full rulebook and decision log live in `pipeline/extraction_config.py`.

## How accuracy was measured

LLM extraction is only useful if you know how often it's right. Evaluation used blind human labels, a development set and a held-out set.

| Set | Purpose | Result (schema v2.3) |
|---|---|---|
| Development (20 releases) | Used to design and refine the rules | ≈100% on all fields. **Not quoted as accuracy**: the rules were tuned on it |
| Held-out (15 unseen releases), raw | First-pass human labels vs model | 46–100% by field |
| Held-out, adjudicated | Disagreements reviewed against the frozen rulebook | 90–100% by field |

How to read this:
- The gap between development and raw held-out scores was the expected sign of **overfitting** to the development set.
- Most raw held-out disagreements were **human labeling drift**, e.g. counting a statutory maximum as a penalty, or labeling a campaign roundup as a single case. One wrong relevance decision **cascades** into misses on every detail field.
- Adjudication was done with the model's answers visible, so the adjudicated score is treated as an **upper bound** and the raw score as a **lower bound**. A second independent labeler is the next step.
- Samples are small (≈10 real cases in the held-out set). These numbers are directional, not precise.

What evaluation taught me:
- **The first held-out evaluation was invalid.** A buggy export overwrote the development answer key, so the "fresh" sample overlapped the training data. I caught it because a near-perfect score looked suspicious, recovered the original labels from Git history, added an overwrite guard and re-ran a genuinely held-out test.
- **Rule fixes have side effects.** One rule change fixed two items and broke a third, caught only because every change was regression-tested against the full set.
- **Evidence quotes make the model auditable.** The model flagged a money laundering charge I had missed: the release described an 18 U.S.C. § 1957 charge ("monetary transactions in criminally derived property") without ever using the words "money laundering". The verbatim quote let me verify it in seconds.

## Engineering decisions

- **Idempotent at every step**: primary-key ingestion, an anti-join cache for extraction, full dbt rebuilds. Reruns never duplicate records or LLM spend. A cloud run immediately after a local run extracted zero documents.
- **Structured outputs**: extraction is constrained to a JSON schema with controlled vocabularies, so every record parses and every category can be trended.
- **Versioned extractions**: every record is stamped with model and schema version; versions coexist for before/after comparison.
- **Hallucination control**: penalty, ML and TF claims must quote the source verbatim, and the quote is checked against the release text. (This catches invented amounts, not misclassified ones, which is why evaluation matters.)
- **Deterministic brief**: the brief is assembled from validated fields rather than generated by the LLM, so the last step adds no new hallucination risk.
- **Case-level dedupe**: record IDs are unique but cases aren't; a normalized title key with `row_number()` keeps the earliest copy. An entity-name key was tested and rejected because LLM-extracted names vary between copies of the same case.
- **Cost control**: keyword pre-filter, cache, per-run cap, smallest model that does the job. Extraction costs roughly $0.0006 per press release.
- **Reproducible cloud runs**: pinned dependencies (including a DuckDB version pin after a cloud compatibility issue), encrypted secrets, a fail-fast orchestrator.

## First analysis (illustrative)

Among fraud cases the DOJ publicized in the initial window, about **8 of 21 (38%) included a money laundering charge**.

Two caveats, stated plainly:
- With 21 cases, the plausible range is wide (roughly 20–60%). It narrows as daily runs accumulate.
- Press releases over-represent large, newsworthy cases, so this describes **publicized** cases, not all prosecutions.

## Known limitations & roadmap

- **DOJ only.** OFAC and FinCEN sources are next; they carry most sanctions and institutional AML actions.
- **One case per release.** Roundup releases are excluded rather than split into their cases. v3 would extract a list of cases per release and dedupe at case level.
- **Taxonomy gaps found in evaluation:** separate *what* (predicate) from *how* (cyber- or AI-enabled methods); define the theft vs fraud boundary; consider a forgery category.
- **Dedupe misses cases republished under different headlines.**
- **Small evaluation sets; single labeler.**
- **Coming next:** a public website with the daily brief and trend charts, refreshed by the daily run.

## Repository structure

```
fincrime-intel/
├── run_pipeline.py              # one command: ingest → dbt → extract → dbt → brief
├── pipeline/                    # production code (runs daily)
│   ├── db.py                    # single database connection
│   ├── ingest_doj.py
│   ├── extraction_config.py     # model, JSON schema, rulebook, schema version
│   ├── extract_all.py
│   └── build_brief.py
├── models/                      # dbt: staging / intermediate / marts + tests
├── evaluation/                  # labeling, scoring, answer keys
│   └── labels/
├── scripts/one_off/             # migrations, kept for the record
└── .github/workflows/daily.yml  # daily schedule
```

## Run it yourself

```bash
git clone https://github.com/NiranjaniKrishnan/fincrime-intel.git
cd fincrime-intel
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

Create a `.env` file:
```
ANTHROPIC_API_KEY=your-key
MOTHERDUCK_TOKEN=your-token
```
(To use a local DuckDB file instead of MotherDuck, add `FINCRIME_DB=fincrime.duckdb`.)

Then:
```bash
python run_pipeline.py
python -m evaluation.evaluate
```

## About

Built by **Niranjani Anantha Krishnan**, a CAMS-certified financial crime and compliance data professional. Previously Insights Analyst on Meta's Payments Compliance team and Senior Associate at PwC specialising in sanctions screening, PEP screening, regulatory reporting and, data analytics.

https://www.linkedin.com/in/niranjani-anantha-krishnan-cams-a3471711a/

## Disclaimer

Data comes from public U.S. Department of Justice press releases. Indictments and charges are allegations; all defendants are presumed innocent until proven guilty. Summaries are AI-generated and may contain errors, so always verify against the linked source. This project is not legal advice.
