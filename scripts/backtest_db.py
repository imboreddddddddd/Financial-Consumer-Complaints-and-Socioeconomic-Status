"""
Backtest the loaded MySQL database (final tables and views).

This script counts what is inside the final tables and analysis views and
compares those counts to two sources:
    1. the reference counts from the CFPB API snapshot (the "expected" column), and
    2. the raw CSV backtest in docs/backtest_raw.txt (the "raw CSV" column),
       so we can see whether anything was lost or changed between the raw
       files and the database.
The results are saved as a plain text report at docs/backtest_db.txt.

Run from the repo root (uses the database named in .env):
    .venv/bin/python scripts/backtest_db.py

The script only READS the database. The session is set to READ ONLY
before any query runs, so it cannot change data even by mistake.
Every count is done with an aggregate in SQL (COUNT, SUM, GROUP BY), so no
large table is pulled into Python.

How a check works:
    expected  = the reference number we were told to expect
    observed  = the number we counted in the database
    abs diff  = observed - expected
    % diff    = (observed - expected) / expected * 100
    A check is FLAGGED when |% diff| is more than 0.5%. When the expected
    value is 0, any observed value other than 0 is flagged.
"""
import re
import sys
import time
from datetime import datetime
from pathlib import Path

import pymysql

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))
import config  # noqa: E402  (needs the sys.path line above)

RAW_REPORT = REPO_ROOT / "docs" / "backtest_raw.txt"
REPORT_FILE = REPO_ROOT / "docs" / "backtest_db.txt"
FLAG_THRESHOLD_PCT = 0.5

# ---------------------------------------------------------------------------
# Reference counts from the CFPB API snapshot checked on 2026-12-06.
# ---------------------------------------------------------------------------
REF_TOTAL = 5_766_690
REF_PRODUCTS = {
    "Credit reporting or other personal consumer reports": 2_767_637,
    "Credit reporting, credit repair services, or other personal consumer reports": 1_840_247,
    "Debt collection": 407_606,
    "Checking or savings account": 194_070,
    "Credit card or prepaid card": 140_890,
    "Mortgage": 118_748,
    "Credit card": 97_861,
    "Money transfer, virtual currency, or money service": 66_236,
    "Vehicle loan or lease": 49_586,
    "Student loan": 41_735,
    "Payday loan, title loan, or personal loan": 18_997,
    "Payday loan, title loan, personal loan, or advance loan": 11_595,
    "Prepaid card": 8_585,
    "Debt or credit management": 2_897,
}
# Category name in the database -> product names that belong to it.
REF_CATEGORY_GROUPS = {
    "Credit reporting": [
        "Credit reporting or other personal consumer reports",
        "Credit reporting, credit repair services, or other personal consumer reports",
    ],
    "Credit card or prepaid card": ["Credit card or prepaid card", "Credit card", "Prepaid card"],
    "Payday, title, or personal loan": [
        "Payday loan, title loan, or personal loan",
        "Payday loan, title loan, personal loan, or advance loan",
    ],
}
REF_TOP_STATES = {"FL": 771_356, "TX": 702_892, "CA": 592_308, "GA": 429_930, "NY": 370_422}
REF_BLANK_STATE = 24_900  # approximate
REF_OTHER_CODES = {"VI": 1_376, "AE": 1_009, "AP": 508, "GU": 202, "AA": 59,
                   "AS": 39, "MP": 34, "MH": 2, "FM": 1}
REF_UM = 643
REF_TAG_SM_ONLY = 235_391      # tag field exactly "Servicemember"
REF_TAG_OA_ONLY = 92_216       # tag field exactly "Older American"
REF_TAG_BOTH = 27_895          # tag field "Older American, Servicemember"


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def load_raw_observed(path):
    """Read the 'Observed' column of docs/backtest_raw.txt into a dict.

    Each check line looks like:
        <label>   <expected>  <observed>  <abs diff>  <% diff>  PASS
    Columns are separated by 2 or more spaces.
    """
    # The label itself can contain double spaces, e.g.
    # "Credit card or prepaid card  (3 names)", so match the 5 value
    # columns from the right and keep everything before them as the label.
    pattern = re.compile(
        r"^(?P<label>.+?)\s{2,}(?P<exp>[\d,.]+)\s+(?P<obs>[\d,.]+)\s+"
        r"(?P<abs>[+\-][\d,.]+)\s+(?P<pct>\S+)\s+(?:PASS|FLAG)\s*$"
    )
    observed = {}
    if not path.exists():
        return observed
    for line in path.read_text().splitlines():
        match = pattern.match(line.strip())
        if match and match["label"] not in observed:
            observed[match["label"]] = float(match["obs"].replace(",", ""))
    return observed


def fmt_num(value):
    """Format a number with thousands separators (2 decimals if not whole)."""
    if value is None:
        return "n/a"
    if float(value).is_integer():
        return f"{int(value):,}"
    return f"{value:,.2f}"


def pct_diff(expected, observed):
    if expected in (None, 0):
        return None
    return (observed - expected) / expected * 100


def is_flagged(expected, observed):
    if expected is None:
        return False
    if expected == 0:
        return observed != 0
    return abs(pct_diff(expected, observed)) > FLAG_THRESHOLD_PCT


def format_table(headers, rows, right_align_from=1):
    """Plain-text table with a dashed line under the headers."""
    rows = [[str(c) for c in r] for r in rows]
    widths = [max(len(h), *(len(r[i]) for r in rows)) if rows else len(h)
              for i, h in enumerate(headers)]
    def line(cells):
        out = []
        for i, c in enumerate(cells):
            out.append(c.ljust(widths[i]) if i < right_align_from else c.rjust(widths[i]))
        return "  ".join(out).rstrip()
    text = [line(headers), line(["-" * w for w in widths])]
    text += [line(r) for r in rows]
    return "\n".join(text)


class Backtest:
    """Collects checks by section and writes the report."""

    def __init__(self, raw_observed):
        self.raw = raw_observed
        self.sections = []          # list of (title, [check dicts])
        self.info = []              # list of (title, text)

    def section(self, title):
        self.sections.append((title, []))

    def check(self, label, expected, observed, raw_label=None, note=""):
        raw_value = self.raw.get(raw_label) if raw_label else None
        self.sections[-1][1].append({
            "label": label + (f"  ({note})" if note else ""),
            "expected": expected,
            "observed": observed,
            "raw": raw_value,
            "flag": is_flagged(expected, observed),
        })

    def add_info(self, title, text):
        self.info.append((title, text))

    def all_checks(self):
        return [c for _, checks in self.sections for c in checks]

    def render(self, header_lines):
        checks = self.all_checks()
        flagged = [c for c in checks if c["flag"]]
        out = []
        bar = "=" * 78
        out += [bar, "DATABASE BACKTEST: final tables and views vs reference and raw CSVs", bar]
        out += header_lines
        out.append("")
        out.append(f"SUMMARY: {len(checks)} checks, {len(checks) - len(flagged)} passed, "
                   f"{len(flagged)} flagged")
        out.append("")
        out.append("Columns: Expected = CFPB snapshot reference (or a value derived from it or from")
        out.append("another database count, as the label says). Raw CSV = the Observed value in")
        out.append("docs/backtest_raw.txt for the same check (blank when the raw backtest has no")
        out.append("matching line). Abs and % diff compare Observed with Expected.")
        out.append("")
        out.append("FLAGGED CHECKS: " + ("none" if not flagged else ""))
        for c in flagged:
            out.append(f"  - {c['label']}: expected {fmt_num(c['expected'])}, "
                       f"observed {fmt_num(c['observed'])}")
        out.append("")
        headers = ["Check", "Expected", "Raw CSV", "Observed", "Abs diff", "% diff", "Status"]
        for title, sec_checks in self.sections:
            out += [bar, title.upper(), bar]
            rows = []
            for c in sec_checks:
                exp, obs = c["expected"], c["observed"]
                diff = None if exp is None else obs - exp
                pdiff = pct_diff(exp, obs)
                rows.append([
                    c["label"],
                    fmt_num(exp),
                    "" if c["raw"] is None else fmt_num(c["raw"]),
                    fmt_num(obs),
                    "n/a" if diff is None else (f"{diff:+,.2f}" if not float(diff).is_integer()
                                                else f"{int(diff):+,}"),
                    "n/a" if pdiff is None else f"{pdiff:+.3f}%",
                    "FLAG" if c["flag"] else "PASS",
                ])
            out.append(format_table(headers, rows))
            out.append("")
        for title, text in self.info:
            out += [bar, title.upper(), bar, text, ""]
        out.append(f"SUMMARY: {len(checks)} checks, {len(checks) - len(flagged)} passed, "
                   f"{len(flagged)} flagged")
        return "\n".join(out) + "\n"


# ---------------------------------------------------------------------------
# Database access (read only)
# ---------------------------------------------------------------------------
def connect():
    con = pymysql.connect(host=config.DB_HOST, port=config.DB_PORT, user=config.DB_USER,
                          password=config.DB_PASSWORD, database=config.DB_NAME,
                          charset="utf8mb4")
    with con.cursor() as cur:
        # Any INSERT/UPDATE/DELETE in this session now fails.
        cur.execute("SET SESSION TRANSACTION READ ONLY")
    return con


def q(con, sql):
    with con.cursor() as cur:
        cur.execute(sql)
        return cur.fetchall()


def q1(con, sql):
    return q(con, sql)[0][0]


# ---------------------------------------------------------------------------
# The checks
# ---------------------------------------------------------------------------
PRODUCT_JOIN = """
    FROM complaints AS c
    JOIN sub_products       AS sp ON sp.sub_product_id = c.sub_product_id
    JOIN products           AS p  ON p.product_id = sp.product_id
    JOIN product_categories AS pc ON pc.category_id = p.category_id
"""


def run_checks(con, bt):
    timings = []

    def timed(name, sql, one=False):
        start = time.time()
        result = q1(con, sql) if one else q(con, sql)
        timings.append((name, time.time() - start))
        return result

    # ----- Rows, IDs, staging vs final -----------------------------------
    total = int(timed("complaints count", "SELECT COUNT(*) FROM complaints", one=True))
    id_stats = timed("complaint id stats", """
        SELECT COUNT(DISTINCT complaint_id), MIN(date_received), MAX(date_received),
               SUM(date_received < '2020-01-01' OR date_received > '2024-12-31')
        FROM complaints""")[0]
    stg = timed("staging stats", """
        SELECT COUNT(*),
               SUM(LEFT(TRIM(date_received), 10) BETWEEN '2020-01-01' AND '2024-12-31'),
               COUNT(DISTINCT CASE WHEN LEFT(TRIM(date_received), 10)
                                        BETWEEN '2020-01-01' AND '2024-12-31'
                                   THEN complaint_id END)
        FROM stg_complaints""")[0]
    stg_total, stg_in_range, stg_distinct = (int(x) for x in stg)
    missing_from_final = int(timed("staging ids missing from final", """
        SELECT COUNT(*) FROM (
            SELECT DISTINCT CAST(s.complaint_id AS UNSIGNED) AS id
            FROM stg_complaints AS s
            WHERE LEFT(TRIM(s.date_received), 10) BETWEEN '2020-01-01' AND '2024-12-31'
        ) AS x
        LEFT JOIN complaints AS c ON c.complaint_id = x.id
        WHERE c.complaint_id IS NULL""", one=True))

    bt.section("Rows, IDs and staging vs final")
    bt.check("Final complaints rows", REF_TOTAL, total, "Total rows")
    bt.check("Distinct complaint_id in complaints", REF_TOTAL, int(id_stats[0]), "Distinct complaint_id")
    bt.check("Staging rows (stg_complaints)", REF_TOTAL, stg_total, "Total rows")
    bt.check("Staging rows in study period", stg_total, stg_in_range,
             note="expected = all staging rows")
    bt.check("Duplicate staging IDs in period", 0, stg_in_range - stg_distinct,
             "Duplicate complaint_id rows")
    bt.check("Final rows minus distinct staging IDs", 0, total - stg_distinct)
    bt.check("Staging IDs not found in complaints", 0, missing_from_final)
    bt.check("Final complaints outside 2020-01-01..2024-12-31", 0, int(id_stats[3] or 0),
             "Rows before 2020-01-01")
    bt.add_info("Date range in complaints",
                f"min(date_received) = {id_stats[1]}, max(date_received) = {id_stats[2]}")

    # ----- Products --------------------------------------------------------
    prod_rows = timed("complaints by product", f"""
        SELECT p.product_name, pc.category_name, COUNT(*) {PRODUCT_JOIN}
        GROUP BY p.product_name, pc.category_name""")
    prod_counts = {r[0]: int(r[2]) for r in prod_rows}
    prod_category = {r[0]: r[1] for r in prod_rows}
    bt.section("Products (14 CFPB product names)")
    for name, ref in REF_PRODUCTS.items():
        bt.check(name, ref, prod_counts.get(name, 0), name)
    extra = [n for n in prod_counts if n not in REF_PRODUCTS]
    bt.check(f"Products not in the reference list ({len(extra)} names)", 0, len(extra),
             "Products not in the reference list  (0 names)")
    bt.check("Rows in products table", len(REF_PRODUCTS), int(q1(con, "SELECT COUNT(*) FROM products")))

    # ----- Categories -----------------------------------------------------
    cat_counts = {}
    for name, cnt in prod_counts.items():
        cat_counts[prod_category[name]] = cat_counts.get(prod_category[name], 0) + cnt
    raw_cat_labels = {
        "Credit reporting": "Credit reporting  (2 names)",
        "Credit card or prepaid card": "Credit card or prepaid card  (3 names)",
        "Payday, title, or personal loan": "Payday / personal loans  (2 names)",
    }
    bt.section("Product categories")
    for cat, names in REF_CATEGORY_GROUPS.items():
        ref = sum(REF_PRODUCTS[n] for n in names)
        bt.check(f"{cat}  ({len(names)} names)", ref, cat_counts.get(cat, 0), raw_cat_labels[cat])
        wrong = [n for n in names if prod_category.get(n) != cat]
        bt.check(f"{cat}: products mapped elsewhere", 0, len(wrong))
    # Every other product should be its own category with the same name.
    singles = [n for n in REF_PRODUCTS if not any(n in g for g in REF_CATEGORY_GROUPS.values())]
    bad_singles = [n for n in singles if prod_category.get(n) != n]
    bt.check("Ungrouped products not mapped to a same-name category", 0, len(bad_singles))
    bt.check("Rows in product_categories (14 names - 4 merged)", 10,
             int(q1(con, "SELECT COUNT(*) FROM product_categories")))
    bt.check("Product categories with no product", 0, int(q1(con, """
        SELECT COUNT(*) FROM product_categories AS pc
        WHERE NOT EXISTS (SELECT 1 FROM products AS p WHERE p.category_id = pc.category_id)""")))
    cr_share = round(100 * cat_counts.get("Credit reporting", 0) / total, 2)
    bt.check("Credit reporting share of all complaints (%)", 79.90, cr_share,
             "Credit reporting share of all rows (%)  (reference is rounded to 0.1)",
             note="reference rounded to 0.1")

    # ----- States -----------------------------------------------------------
    state_rows = timed("complaints by state", """
        SELECT COALESCE(state_abbreviation, '(NULL)'), COUNT(*)
        FROM complaints GROUP BY state_abbreviation""")
    state_counts = {r[0]: int(r[1]) for r in state_rows}
    top5 = [s for s, _ in sorted(((k, v) for k, v in state_counts.items() if k != "(NULL)"),
                                 key=lambda kv: -kv[1])[:5]]
    bt.section("States")
    for st, ref in REF_TOP_STATES.items():
        bt.check(f"State {st}", ref, state_counts.get(st, 0), f"State {st}")
    bt.check(f"Top 5 states are FL, TX, CA, GA, NY in order (1 = yes; observed {', '.join(top5)})",
             1, int(top5 == list(REF_TOP_STATES)),
             "Top 5 states match FL, TX, CA, GA, NY in order  (1 = yes, 0 = no; observed FL, TX, CA, GA, NY)")
    bt.check("NULL state", REF_BLANK_STATE, state_counts.get("(NULL)", 0),
             "Blank state  (reference is approximate)", note="reference is approximate")
    raw_blank = bt.raw.get("Blank state  (reference is approximate)")
    if raw_blank is not None:
        bt.check("NULL state vs raw blank state count", int(raw_blank), state_counts.get("(NULL)", 0),
                 note="expected = raw CSV blank count")
    unknown_codes = int(q1(con, """
        SELECT COUNT(*) FROM complaints AS c
        LEFT JOIN states AS s ON s.state_abbreviation = c.state_abbreviation
        WHERE c.state_abbreviation IS NOT NULL AND s.state_abbreviation IS NULL"""))
    bt.check("Complaint state codes missing from states table", 0, unknown_codes)
    bt.check("Distinct state values incl. NULL", 63,
             len(state_counts), note="expected = raw CSV informational count, 63")

    # ----- Territory, military, UM ---------------------------------------
    bt.section("Territory, military and freely associated codes")
    for st, ref in REF_OTHER_CODES.items():
        bt.check(f"State {st}", ref, state_counts.get(st, 0), f"State {st}")
    bt.check("Territory and military total", sum(REF_OTHER_CODES.values()),
             sum(state_counts.get(s, 0) for s in REF_OTHER_CODES), "Territory and military total")
    bt.check("UM (was UNITED STATES MINOR OUTLYING ISLANDS)", REF_UM, state_counts.get("UM", 0),
             "UNITED STATES MINOR OUTLYING ISLANDS")
    juris = dict(q(con, "SELECT jurisdiction_type, COUNT(*) FROM states GROUP BY jurisdiction_type"))
    bt.check("states table rows", 63, int(q1(con, "SELECT COUNT(*) FROM states")))
    bt.add_info("states table by jurisdiction_type",
                "\n".join(f"{k:<26} {v}" for k, v in sorted(juris.items())))

    # ----- Tags -------------------------------------------------------------
    tag = timed("tag combinations", """
        SELECT
            SUM(sm = 1 AND oa = 0), SUM(sm = 0 AND oa = 1), SUM(sm = 1 AND oa = 1),
            COUNT(*), SUM(n)
        FROM (
            SELECT ct.complaint_id,
                   MAX(t.tag_name = 'Servicemember')  AS sm,
                   MAX(t.tag_name = 'Older American') AS oa,
                   COUNT(*) AS n
            FROM complaint_tags AS ct JOIN tags AS t ON t.tag_id = ct.tag_id
            GROUP BY ct.complaint_id
        ) AS per_complaint""")[0]
    sm_only, oa_only, both, tagged, tag_rows = (int(x) for x in tag)
    bt.section("Tags (complaint_tags holds one row per complaint and tag)")
    bt.check('Complaints with only "Servicemember"', REF_TAG_SM_ONLY, sm_only, 'Tag "Servicemember"')
    bt.check('Complaints with only "Older American"', REF_TAG_OA_ONLY, oa_only, 'Tag "Older American"')
    bt.check("Complaints with both tags", REF_TAG_BOTH, both, 'Tag "Older American, Servicemember"')
    bt.check("Servicemember tag rows (only + both)", REF_TAG_SM_ONLY + REF_TAG_BOTH, sm_only + both)
    bt.check("Older American tag rows (only + both)", REF_TAG_OA_ONLY + REF_TAG_BOTH, oa_only + both)
    bt.check("complaint_tags rows (235,391 + 92,216 + 2 x 27,895)",
             REF_TAG_SM_ONLY + REF_TAG_OA_ONLY + 2 * REF_TAG_BOTH, tag_rows)
    bt.check("Complaints with at least one tag", REF_TAG_SM_ONLY + REF_TAG_OA_ONLY + REF_TAG_BOTH, tagged)
    bt.check("Rows in tags table", 2, int(q1(con, "SELECT COUNT(*) FROM tags")))

    # ----- Other columns vs raw CSV (no CFPB snapshot reference) ---------------
    bt.section("Other columns vs raw CSV backtest (expected = raw CSV observed)")
    years = dict((int(y), int(n)) for y, n in timed("complaints by year", """
        SELECT YEAR(date_received), COUNT(*) FROM complaints GROUP BY YEAR(date_received)"""))
    raw_years = {2020: 444_212, 2021: 495_940, 2022: 800_245, 2023: 1_292_041, 2024: 2_734_252}
    for y, n in raw_years.items():
        bt.check(f"Complaints received in {y}", n, years.get(y, 0))
    timely = dict(q(con, """SELECT COALESCE(response_was_timely, -1), COUNT(*)
                            FROM complaints GROUP BY response_was_timely"""))
    bt.check("Timely = 1 (Yes)", 5_737_628, int(timely.get(1, 0)))
    bt.check("Timely = 0 (No)", 29_062, int(timely.get(0, 0)))
    bt.check("Timely NULL", 0, int(timely.get(-1, 0)))
    channels = dict(q(con, """
        SELECT COALESCE(ch.channel_name, '(NULL)'), COUNT(*) FROM complaints AS c
        LEFT JOIN submission_channels AS ch ON ch.channel_id = c.channel_id
        GROUP BY ch.channel_name"""))
    for name, n in [("Web", 5_559_102), ("Phone", 104_958), ("Referral", 70_200),
                    ("Postal mail", 27_055), ("Fax", 5_358), ("Email", 17)]:
        bt.check(f"Channel {name}", n, int(channels.get(name, 0)))
    responses = dict(q(con, """
        SELECT COALESCE(cr.response_name, '(NULL)'), COUNT(*) FROM complaints AS c
        LEFT JOIN company_responses AS cr ON cr.response_id = c.response_id
        GROUP BY cr.response_name"""))
    for name, n in [("Closed with explanation", 3_427_879), ("Closed with non-monetary relief", 2_246_276),
                    ("Closed with monetary relief", 88_053), ("Untimely response", 4_461),
                    ("In progress", 1), ("(NULL)", 20)]:
        bt.check(f"Response {name}", n, int(responses.get(name, 0)))
    n_companies = int(q1(con, "SELECT COUNT(*) FROM companies"))
    bt.check("Companies (raw distinct names, before case merge)", 5_887, n_companies,
             "Distinct companies (non-blank)",
             note="lower is expected: case/accent variants merge")
    not_spec = q(con, f"""
        SELECT SUM(sp.sub_product_name = 'Not specified'), SUM(i.issue_name = 'Not specified')
        FROM complaints AS c
        JOIN sub_products AS sp ON sp.sub_product_id = c.sub_product_id
        JOIN issues AS i ON i.issue_id = c.issue_id""")[0]
    bt.check("Sub-product 'Not specified'", 98, int(not_spec[0]), "Blank sub_product")
    bt.check("Issue 'Not specified'", 6, int(not_spec[1]), "Blank issue")

    # ----- Demographics ---------------------------------------------------
    bt.section("Census demographics")
    demo = q(con, """
        SELECT COUNT(*), COUNT(DISTINCT data_period),
               SUM(total_population IS NULL OR median_household_income_usd IS NULL
                   OR poverty_rate_pct IS NULL OR bachelors_degree_or_higher_pct IS NULL
                   OR unemployment_rate_pct IS NULL),
               SUM(total_population), MIN(median_household_income_usd),
               MAX(median_household_income_usd), MIN(bachelors_degree_or_higher_pct),
               MAX(bachelors_degree_or_higher_pct)
        FROM state_demographics""")[0]
    bt.check("state_demographics rows", 52, int(demo[0]), "Rows in acs_raw.csv")
    bt.check("stg_acs rows", 52, int(q1(con, "SELECT COUNT(*) FROM stg_acs")), "Rows in acs_raw.csv")
    bt.check("Distinct data_period values", 1, int(demo[1]))
    bt.check("Rows with a NULL Census value", 0, int(demo[2]))
    bt.check("Demographic places = 50 states + DC + PR", 52, int(q1(con, """
        SELECT COUNT(*) FROM state_demographics AS d JOIN states AS s USING (state_abbreviation)
        WHERE s.jurisdiction_type IN ('State', 'District') OR s.state_abbreviation = 'PR'""")))
    bt.check("Min median income (USD)", 26_297, int(demo[4]))
    bt.check("Max median income (USD)", 109_870, int(demo[5]))
    bt.check("Min bachelor's+ (%)", 24.1, float(demo[6]), note="raw rounded to 0.1")
    bt.check("Max bachelor's+ (%)", 64.2, float(demo[7]), note="raw rounded to 0.1")

    # ----- Views --------------------------------------------------------------
    with_demo = int(q1(con, """
        SELECT COUNT(*) FROM complaints AS c
        JOIN state_demographics AS d ON d.state_abbreviation = c.state_abbreviation"""))
    with_state = total - state_counts.get("(NULL)", 0)
    ref_with_demo = REF_TOTAL - 24_873 - sum(REF_OTHER_CODES.values()) - REF_UM

    bt.section("View v_state_complaint_rates")
    vr = timed("v_state_complaint_rates", """
        SELECT COUNT(*), SUM(complaint_count),
               SUM(ABS(complaints_per_1000_residents
                       - ROUND(1000 * complaint_count / total_population, 3)) > 0.0005),
               COUNT(DISTINCT state_abbreviation)
        FROM v_state_complaint_rates""")[0]
    bt.check("Rows", 52, int(vr[0]))
    bt.check("Distinct states", 52, int(vr[3]))
    bt.check("Sum of complaint_count = complaints whose state has demographics", with_demo, int(vr[1]),
             note="expected from a direct join")
    bt.check("Same sum vs reference arithmetic (total - blank - territories/military - UM)",
             ref_with_demo, int(vr[1]))
    bt.check("Rows whose rate differs from 1000 * count / population", 0, int(vr[2]))

    bt.section("View v_state_product_mix")
    vm = timed("v_state_product_mix", """
        SELECT COUNT(*), SUM(complaint_count), COUNT(DISTINCT state_abbreviation),
               COUNT(DISTINCT product_name), COUNT(DISTINCT category_name)
        FROM v_state_product_mix""")[0]
    pairs = int(q1(con, """
        SELECT COUNT(*) FROM (
            SELECT DISTINCT c.state_abbreviation, sp.product_id
            FROM complaints AS c
            JOIN state_demographics AS d ON d.state_abbreviation = c.state_abbreviation
            JOIN sub_products AS sp ON sp.sub_product_id = c.sub_product_id) AS x"""))
    pct_bad = int(q1(con, """
        SELECT COUNT(*) FROM (
            SELECT state_abbreviation, SUM(pct_of_state_complaints) AS s
            FROM v_state_product_mix GROUP BY state_abbreviation
            HAVING ABS(s - 100) > 0.2) AS x"""))
    bt.check("Rows = distinct (state, product) pairs among the 52 places", pairs, int(vm[0]))
    bt.check("Sum of complaint_count = complaints whose state has demographics", with_demo, int(vm[1]))
    bt.check("Distinct states", 52, int(vm[2]))
    bt.check("Distinct products", 14, int(vm[3]))
    bt.check("Distinct categories", 10, int(vm[4]))
    bt.check("States whose product shares do not sum to 100 +/- 0.2", 0, pct_bad)

    bt.section("View v_state_company_responses")
    vc = timed("v_state_company_responses", """
        SELECT COUNT(*), SUM(complaint_count), COUNT(DISTINCT state_abbreviation),
               SUM(CASE WHEN company_response_to_consumer = 'Not recorded' THEN complaint_count ELSE 0 END)
        FROM v_state_company_responses""")[0]
    null_resp_with_state = int(q1(con, """
        SELECT COUNT(*) FROM complaints WHERE state_abbreviation IS NOT NULL AND response_id IS NULL"""))
    bt.check("Sum of complaint_count = complaints with a state", with_state, int(vc[1]))
    bt.check("Distinct place codes = distinct non-NULL complaint states", len(state_counts) - 1, int(vc[2]))
    bt.check("'Not recorded' complaints = NULL response with a state", null_resp_with_state, int(vc[3]))

    bt.section("View v_complaints_detail")
    vd = timed("v_complaints_detail count", "SELECT COUNT(*) FROM v_complaints_detail", one=True)
    vd_cat = timed("v_complaints_detail by category", """
        SELECT SUM(category_name = 'Credit reporting'), SUM(state_abbreviation IS NULL),
               SUM(state_name IS NULL AND state_abbreviation IS NOT NULL)
        FROM v_complaints_detail""")[0]
    vd_tags = timed("v_complaints_detail tags", """
        SELECT SUM(tags = 'Servicemember'), SUM(tags = 'Older American'),
               SUM(tags = 'Older American, Servicemember')
        FROM v_complaints_detail WHERE tags IS NOT NULL""")[0]
    bt.check("Rows = complaints", total, int(vd))
    bt.check("Rows vs reference total", REF_TOTAL, int(vd))
    bt.check("Credit reporting rows", sum(REF_PRODUCTS[n] for n in REF_CATEGORY_GROUPS["Credit reporting"]),
             int(vd_cat[0]))
    bt.check("NULL state rows", state_counts.get("(NULL)", 0), int(vd_cat[1]))
    bt.check("Rows with a state code but no state name", 0, int(vd_cat[2]))
    bt.check('tags = "Servicemember"', REF_TAG_SM_ONLY, int(vd_tags[0] or 0), 'Tag "Servicemember"')
    bt.check('tags = "Older American"', REF_TAG_OA_ONLY, int(vd_tags[1] or 0), 'Tag "Older American"')
    bt.check('tags = "Older American, Servicemember"', REF_TAG_BOTH, int(vd_tags[2] or 0),
             'Tag "Older American, Servicemember"')

    # ----- Reconciliation note -------------------------------------------
    bt.add_info("Population reconciliation (raw -> staging -> final -> per-capita views)", "\n".join([
        f"Raw CSV rows                                 {int(bt.raw.get('Total rows', 0)):>10,}",
        f"Staging rows (stg_complaints)                {stg_total:>10,}",
        f"Final complaints                             {total:>10,}",
        f"  minus NULL state                           {state_counts.get('(NULL)', 0):>10,}",
        f"  = complaints with a state                  {with_state:>10,}"
        "   (v_state_company_responses)",
        f"  minus territory/military codes             {sum(state_counts.get(s, 0) for s in REF_OTHER_CODES):>10,}",
        f"  minus UM                                   {state_counts.get('UM', 0):>10,}",
        f"  minus other codes without demographics     "
        f"{with_state - with_demo - sum(state_counts.get(s, 0) for s in REF_OTHER_CODES) - state_counts.get('UM', 0):>10,}",
        f"  = complaints in the 52 places              {with_demo:>10,}"
        "   (v_state_complaint_rates, v_state_product_mix)",
        f"Share of all complaints in the 52 places     {100 * with_demo / total:>9.3f}%",
    ]))
    bt.add_info("Query timings (seconds)", "\n".join(f"{n:<40} {t:8.2f}" for n, t in timings))


def main():
    start = time.time()
    raw = load_raw_observed(RAW_REPORT)
    bt = Backtest(raw)
    con = connect()
    try:
        server = q1(con, "SELECT VERSION()")
        run_checks(con, bt)
    finally:
        con.close()
    header = [
        f"Run date:        {datetime.now():%Y-%m-%d %H:%M:%S}",
        "Script:          scripts/backtest_db.py",
        f"Database:        {config.DB_NAME} on {config.DB_HOST}:{config.DB_PORT} (MySQL {server}), read only",
        f"Raw backtest:    docs/backtest_raw.txt ({len(raw)} observed values read)",
        "Study period:    2020-01-01 to 2024-12-31",
        f"Run time:        {time.time() - start:.1f} seconds",
        f"Flag rule:       |% diff| > {FLAG_THRESHOLD_PCT}% (or any nonzero value when 0 is expected)",
        "",
        "Note: the reference counts come from a CFPB API snapshot checked on 2026-12-06.",
        "The blank-state reference (24,900) is approximate.",
    ]
    report = bt.render(header)
    REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)
    REPORT_FILE.write_text(report)
    checks = bt.all_checks()
    flagged = sum(c["flag"] for c in checks)
    print(f"{len(checks)} checks, {len(checks) - flagged} passed, {flagged} flagged")
    print(f"Report saved to {REPORT_FILE.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
