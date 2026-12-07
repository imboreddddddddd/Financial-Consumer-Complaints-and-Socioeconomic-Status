"""
Backtest the raw data files before they go into MySQL.

This script reads the raw CFPB complaint CSVs and the Census ACS CSV with
pandas (no database), counts what is inside them, and compares those counts
to the CFPB reference numbers in CLAUDE.md. The results are saved as a plain
text report at docs/backtest_raw.txt.

Run from the repo root:
    .venv/bin/python scripts/backtest_csv.py

How a check works:
    expected  = the reference number we were told to expect
    observed  = the number we counted in the files
    abs diff  = observed - expected
    % diff    = (observed - expected) / expected * 100
    A check is FLAGGED when |% diff| is more than 0.5%. When the expected
    value is 0, any observed value other than 0 is flagged (a % of 0 is not
    defined).
"""
import time
from collections import Counter
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------
# Paths. Everything is relative to the repo root, which is one folder above
# this script (scripts/ -> repo root).
# ---------------------------------------------------------------------------
REPO_ROOT = Path(__file__).resolve().parent.parent
CFPB_DIR = REPO_ROOT / "data" / "staging" / "cfpb"
ACS_FILE = REPO_ROOT / "data" / "staging" / "acs_raw.csv"
REPORT_FILE = REPO_ROOT / "docs" / "backtest_raw.txt"

# Study period and flag threshold.
START_DATE = date(2020, 1, 1)
END_DATE = date(2024, 12, 31)
EXPECTED_FILE_COUNT = 60
FLAG_THRESHOLD_PCT = 0.5

# Only read the CFPB columns we actually count. Skipping the others
# (date_sent_to_company, sub_issue, zip_code, company_public_response)
# keeps memory use lower.
CFPB_COLUMNS = [
    "complaint_id",
    "date_received",
    "product",
    "sub_product",
    "issue",
    "company",
    "state",
    "tags",
    "submitted_via",
    "company_response",
    "timely",
]

# ---------------------------------------------------------------------------
# Reference counts from CLAUDE.md (CFPB API snapshot checked 2026-12-06).
# ---------------------------------------------------------------------------
EXPECTED_TOTAL = 5_766_690

EXPECTED_PRODUCTS = {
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

# Product labels changed during 2020-2024, so some categories combine names.
CATEGORY_GROUPS = {
    "Credit reporting": [
        "Credit reporting or other personal consumer reports",
        "Credit reporting, credit repair services, or other personal consumer reports",
    ],
    "Credit card or prepaid card": [
        "Credit card or prepaid card",
        "Credit card",
        "Prepaid card",
    ],
    "Payday / personal loans": [
        "Payday loan, title loan, or personal loan",
        "Payday loan, title loan, personal loan, or advance loan",
    ],
}

EXPECTED_CREDIT_REPORTING_SHARE = 79.9  # percent of all complaints

EXPECTED_TOP_STATES = {
    "FL": 771_356,
    "TX": 702_892,
    "CA": 592_308,
    "GA": 429_930,
    "NY": 370_422,
}

EXPECTED_BLANK_STATE = 24_900  # CLAUDE.md says "about 24,900"

# Territory and military mail codes that are not in our states table.
EXPECTED_TERRITORY_CODES = {
    "VI": 1_376,
    "AE": 1_009,
    "AP": 508,
    "GU": 202,
    "AA": 59,
    "AS": 39,
    "MP": 34,
    "MH": 2,
    "FM": 1,
}
EXPECTED_TERRITORY_TOTAL = 3_230
MINOR_ISLANDS_NAME = "UNITED STATES MINOR OUTLYING ISLANDS"
EXPECTED_MINOR_ISLANDS = 643

EXPECTED_TAGS = {
    "Servicemember": 235_391,
    "Older American": 92_216,
    "Older American, Servicemember": 27_895,
}

# The 50 states plus DC and PR (the 52 places in our ACS data).
VALID_STATE_CODES = {
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA",
    "HI", "ID", "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD",
    "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ",
    "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC",
    "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY",
    "DC", "PR",
}

# ACS: the 52 FIPS codes we expect (50 states + 11 DC + 72 PR).
STATE_FIPS = [
    "01", "02", "04", "05", "06", "08", "09", "10", "12", "13",
    "15", "16", "17", "18", "19", "20", "21", "22", "23", "24",
    "25", "26", "27", "28", "29", "30", "31", "32", "33", "34",
    "35", "36", "37", "38", "39", "40", "41", "42", "44", "45",
    "46", "47", "48", "49", "50", "51", "53", "54", "55", "56",
]
EXPECTED_FIPS = set(STATE_FIPS) | {"11", "72"}

ACS_NUMERIC_COLUMNS = [
    "B01003_001E",     # total population
    "B19013_001E",     # median household income
    "B15003_001E",     # population 25+ (education universe)
    "B15003_022E",     # bachelor's degree
    "B15003_023E",     # master's degree
    "B15003_024E",     # professional degree
    "B15003_025E",     # doctorate
    "S1701_C03_001E",  # poverty rate (%)
    "S2301_C04_001E",  # unemployment rate (%)
]


# ---------------------------------------------------------------------------
# Small helpers for checks and formatting
# ---------------------------------------------------------------------------
def make_check(section, name, expected, observed, note=""):
    """Build one check as a dict with the differences and a PASS/FLAG status."""
    abs_diff = observed - expected
    if expected == 0:
        pct_diff = None  # % of zero is not defined
        flagged = observed != 0
    else:
        pct_diff = abs_diff / expected * 100
        flagged = abs(pct_diff) > FLAG_THRESHOLD_PCT
    return {
        "section": section,
        "name": name,
        "expected": expected,
        "observed": observed,
        "abs_diff": abs_diff,
        "pct_diff": pct_diff,
        "status": "FLAG" if flagged else "PASS",
        "note": note,
    }


def fmt_num(value):
    """Format a number with commas, or one decimal place for floats."""
    # Whole-number floats (like 582397.0) print without decimals.
    if isinstance(value, float) and not value.is_integer():
        return f"{value:,.2f}"
    if isinstance(value, float):
        return f"{int(value):,}"
    return f"{value:,}"


def fmt_pct(value):
    """Format a % difference, or 'n/a' when it is not defined."""
    if value is None:
        return "n/a"
    return f"{value:+.3f}%"


def format_table(headers, rows, right_align=None):
    """
    Turn a list of rows into an aligned plain-text table.
    right_align is a set of column numbers to right-align (good for numbers).
    """
    right_align = right_align or set()
    text_rows = [[str(cell) for cell in row] for row in rows]
    widths = [len(h) for h in headers]
    for row in text_rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(cell))

    def line(cells):
        parts = []
        for i, cell in enumerate(cells):
            if i in right_align:
                parts.append(cell.rjust(widths[i]))
            else:
                parts.append(cell.ljust(widths[i]))
        return "  ".join(parts).rstrip()

    out = [line(headers), line(["-" * w for w in widths])]
    out.extend(line(row) for row in text_rows)
    return "\n".join(out)


def checks_table(checks):
    """Format a list of checks as a table."""
    headers = ["Check", "Expected", "Observed", "Abs diff", "% diff", "Status"]
    rows = []
    for c in checks:
        name = c["name"] + (f"  ({c['note']})" if c["note"] else "")
        rows.append([
            name,
            fmt_num(c["expected"]),
            fmt_num(c["observed"]),
            f"{c['abs_diff']:+,.2f}" if isinstance(c["abs_diff"], float) else f"{c['abs_diff']:+,}",
            fmt_pct(c["pct_diff"]),
            c["status"],
        ])
    return format_table(headers, rows, right_align={1, 2, 3, 4})


def counter_table(title_col, counter, total=None, sort_by_count=True):
    """Format a Counter as a table of value, count (and % of total)."""
    items = counter.most_common() if sort_by_count else sorted(counter.items())
    headers = [title_col, "Count"] + (["% of rows"] if total else [])
    rows = []
    for value, count in items:
        label = value if value != "" else "(blank)"
        row = [label, f"{count:,}"]
        if total:
            row.append(f"{count / total * 100:.3f}%")
        rows.append(row)
    return format_table(headers, rows, right_align={1, 2})


def month_from_filename(path):
    """
    Read the start and end dates from a name like
    cfpb_2020-01-01_2020-01-31.csv. Returns (start_date, end_date).
    """
    parts = path.stem.split("_")  # ["cfpb", "2020-01-01", "2020-01-31"]
    start = date.fromisoformat(parts[1])
    end = date.fromisoformat(parts[2])
    return start, end


def expected_months():
    """List every (year, month) from START_DATE to END_DATE."""
    months = []
    year, month = START_DATE.year, START_DATE.month
    while (year, month) <= (END_DATE.year, END_DATE.month):
        months.append((year, month))
        month += 1
        if month == 13:
            year, month = year + 1, 1
    return months


# ---------------------------------------------------------------------------
# CFPB: read every monthly file once and keep running counts
# ---------------------------------------------------------------------------
def scan_cfpb_files(files):
    """
    Read each monthly CSV (one at a time, only the needed columns) and add
    its counts to running totals. Returns a dict of results.
    """
    counts = {
        "products": Counter(),
        "states": Counter(),
        "tags": Counter(),
        "timely": Counter(),
        "submitted_via": Counter(),
        "company_response": Counter(),
        "companies": Counter(),
        "years": Counter(),
    }
    blank_sub_product = 0
    blank_issue = 0
    blank_company = 0
    bad_dates = 0          # blank or not a real date
    before_start = 0       # dates before 2020-01-01
    after_end = 0          # dates after 2024-12-31
    non_numeric_ids = 0
    id_arrays = []         # one numpy array of ids per file
    file_rows = []         # per-file summary for the report
    overall_min = None
    overall_max = None

    for path in files:
        start, end = month_from_filename(path)

        # dtype=str keeps every value as text (no surprise number parsing).
        # keep_default_na=False keeps empty cells as "" instead of NaN, and
        # stops pandas from turning text like "NA" into a missing value.
        df = pd.read_csv(
            path,
            dtype=str,
            usecols=CFPB_COLUMNS,
            keep_default_na=False,
        )

        # Strip spaces so " " counts as blank too.
        for col in CFPB_COLUMNS:
            df[col] = df[col].str.strip()

        # --- complaint ids: store as integers so the duplicate check is fast
        ids = pd.to_numeric(df["complaint_id"], errors="coerce")
        non_numeric_ids += int(ids.isna().sum())
        id_arrays.append(ids.dropna().astype("int64").to_numpy())

        # --- dates: the first 10 characters are YYYY-MM-DD
        day_text = df["date_received"].str[:10]
        days = pd.to_datetime(day_text, format="%Y-%m-%d", errors="coerce")
        bad_in_file = int(days.isna().sum())
        bad_dates += bad_in_file
        good_days = days.dropna()

        file_min = good_days.min().date() if len(good_days) else None
        file_max = good_days.max().date() if len(good_days) else None
        # Rows whose date is outside the month named in the file name.
        outside_month = int(
            ((good_days.dt.date < start) | (good_days.dt.date > end)).sum()
        ) + bad_in_file

        before_start += int((good_days.dt.date < START_DATE).sum())
        after_end += int((good_days.dt.date > END_DATE).sum())
        if file_min and (overall_min is None or file_min < overall_min):
            overall_min = file_min
        if file_max and (overall_max is None or file_max > overall_max):
            overall_max = file_max
        counts["years"].update(good_days.dt.year.astype(str))

        # --- value counts for the text columns
        counts["products"].update(df["product"].value_counts().to_dict())
        counts["states"].update(df["state"].value_counts().to_dict())
        counts["tags"].update(df["tags"].value_counts().to_dict())
        counts["timely"].update(df["timely"].value_counts().to_dict())
        counts["submitted_via"].update(df["submitted_via"].value_counts().to_dict())
        counts["company_response"].update(df["company_response"].value_counts().to_dict())
        counts["companies"].update(df["company"].value_counts().to_dict())

        blank_sub_product += int((df["sub_product"] == "").sum())
        blank_issue += int((df["issue"] == "").sum())
        blank_company += int((df["company"] == "").sum())

        file_rows.append({
            "file": path.name,
            "start": start,
            "end": end,
            "rows": len(df),
            "min": file_min,
            "max": file_max,
            "outside": outside_month,
        })
        print(f"  read {path.name}: {len(df):,} rows")

    # Combine all ids and count distinct values.
    all_ids = np.concatenate(id_arrays) if id_arrays else np.array([], dtype="int64")
    distinct_ids = int(np.unique(all_ids).size)

    return {
        "counts": counts,
        "file_rows": file_rows,
        "total_rows": sum(f["rows"] for f in file_rows),
        "distinct_ids": distinct_ids,
        "numeric_ids": int(all_ids.size),
        "non_numeric_ids": non_numeric_ids,
        "blank_sub_product": blank_sub_product,
        "blank_issue": blank_issue,
        "blank_company": blank_company,
        "bad_dates": bad_dates,
        "before_start": before_start,
        "after_end": after_end,
        "min_date": overall_min,
        "max_date": overall_max,
    }


def build_cfpb_checks(files, scan):
    """Turn the CFPB scan results into expected-vs-observed checks."""
    checks = []
    total = scan["total_rows"]
    c = scan["counts"]

    # --- Row and id checks
    s = "Rows and ids"
    checks.append(make_check(s, "Total rows", EXPECTED_TOTAL, total))
    checks.append(make_check(s, "Distinct complaint_id", EXPECTED_TOTAL, scan["distinct_ids"]))
    duplicates = scan["numeric_ids"] - scan["distinct_ids"]
    checks.append(make_check(s, "Duplicate complaint_id rows", 0, duplicates))
    checks.append(make_check(s, "Non-numeric or blank complaint_id", 0, scan["non_numeric_ids"]))

    # --- File and date checks
    s = "Files and dates"
    checks.append(make_check(s, "Monthly files found", EXPECTED_FILE_COUNT, len(files)))
    found_months = {(f["start"].year, f["start"].month) for f in scan["file_rows"]}
    missing_months = [m for m in expected_months() if m not in found_months]
    checks.append(make_check(s, "Months with no file", 0, len(missing_months)))
    files_outside = sum(1 for f in scan["file_rows"] if f["outside"] > 0)
    rows_outside = sum(f["outside"] for f in scan["file_rows"])
    checks.append(make_check(s, "Files with dates outside their month", 0, files_outside))
    checks.append(make_check(s, "Rows with dates outside their file's month", 0, rows_outside))
    checks.append(make_check(s, "Blank or unreadable date_received", 0, scan["bad_dates"]))
    checks.append(make_check(s, "Rows before 2020-01-01", 0, scan["before_start"]))
    checks.append(make_check(s, "Rows after 2024-12-31", 0, scan["after_end"]))

    # --- Product checks (one per name, plus anything unexpected)
    s = "Products"
    for product, expected in EXPECTED_PRODUCTS.items():
        checks.append(make_check(s, product, expected, c["products"].get(product, 0)))
    other_products = {
        p: n for p, n in c["products"].items() if p not in EXPECTED_PRODUCTS
    }
    checks.append(make_check(
        s, "Products not in the reference list", 0, sum(other_products.values()),
        note=f"{len(other_products)} names",
    ))

    # --- Category totals after grouping changed product names
    s = "Product categories"
    for category, names in CATEGORY_GROUPS.items():
        expected = sum(EXPECTED_PRODUCTS[n] for n in names)
        observed = sum(c["products"].get(n, 0) for n in names)
        checks.append(make_check(s, category, expected, observed, note=f"{len(names)} names"))
    credit_reporting = sum(c["products"].get(n, 0) for n in CATEGORY_GROUPS["Credit reporting"])
    share = credit_reporting / total * 100 if total else 0.0
    checks.append(make_check(
        s, "Credit reporting share of all rows (%)",
        EXPECTED_CREDIT_REPORTING_SHARE, round(share, 2),
        note="reference is rounded to 0.1",
    ))

    # --- Top states
    s = "States"
    for state, expected in EXPECTED_TOP_STATES.items():
        checks.append(make_check(s, f"State {state}", expected, c["states"].get(state, 0)))
    observed_top5 = [st for st, _ in c["states"].most_common() if st != ""][:5]
    same_order = observed_top5 == list(EXPECTED_TOP_STATES)
    checks.append(make_check(
        s, "Top 5 states match FL, TX, CA, GA, NY in order", 1, 1 if same_order else 0,
        note="1 = yes, 0 = no; observed " + ", ".join(observed_top5),
    ))
    checks.append(make_check(
        s, "Blank state", EXPECTED_BLANK_STATE, c["states"].get("", 0),
        note="reference is approximate",
    ))

    # --- Territory and military codes
    s = "Territory and military codes"
    for code, expected in EXPECTED_TERRITORY_CODES.items():
        checks.append(make_check(s, f"State {code}", expected, c["states"].get(code, 0)))
    territory_total = sum(c["states"].get(code, 0) for code in EXPECTED_TERRITORY_CODES)
    checks.append(make_check(s, "Territory and military total", EXPECTED_TERRITORY_TOTAL, territory_total))
    checks.append(make_check(
        s, MINOR_ISLANDS_NAME, EXPECTED_MINOR_ISLANDS, c["states"].get(MINOR_ISLANDS_NAME, 0),
    ))
    # Any other state value that is not blank, not one of our 52, and not
    # already counted above. We expect none.
    known = VALID_STATE_CODES | set(EXPECTED_TERRITORY_CODES) | {MINOR_ISLANDS_NAME, ""}
    other_states = {st: n for st, n in c["states"].items() if st not in known}
    checks.append(make_check(
        s, "Other unexpected state values", 0, sum(other_states.values()),
        note=f"{len(other_states)} values",
    ))

    # --- Tags (exact text values)
    s = "Tags"
    for tag, expected in EXPECTED_TAGS.items():
        checks.append(make_check(s, f'Tag "{tag}"', expected, c["tags"].get(tag, 0)))

    return checks, missing_months, other_products, other_states


# ---------------------------------------------------------------------------
# ACS checks
# ---------------------------------------------------------------------------
def build_acs_checks():
    """Read acs_raw.csv and check its rows, codes, blanks, and values."""
    acs = pd.read_csv(ACS_FILE, dtype=str, keep_default_na=False)
    for col in acs.columns:
        acs[col] = acs[col].str.strip()

    checks = []
    s = "ACS"
    checks.append(make_check(s, "Rows in acs_raw.csv", 52, len(acs)))

    fips = set(acs["state"])
    missing_fips = sorted(EXPECTED_FIPS - fips)
    extra_fips = sorted(fips - EXPECTED_FIPS)
    checks.append(make_check(s, "Expected FIPS codes missing", 0, len(missing_fips)))
    checks.append(make_check(s, "Unexpected FIPS codes", 0, len(extra_fips)))
    checks.append(make_check(s, "Duplicate FIPS codes", 0, len(acs) - acs["state"].nunique()))

    # Blank cells anywhere in the file.
    blank_cells = int((acs == "").sum().sum())
    checks.append(make_check(s, "Blank cells (all columns)", 0, blank_cells))

    # Convert the numeric columns. Text that is not a number becomes NaN.
    numbers = acs[ACS_NUMERIC_COLUMNS].apply(pd.to_numeric, errors="coerce")
    non_numeric = int(numbers.isna().sum().sum()) - int((acs[ACS_NUMERIC_COLUMNS] == "").sum().sum())
    checks.append(make_check(s, "Non-numeric values in numeric columns", 0, non_numeric))
    # Census uses big negative codes like -666666666 for "no estimate".
    negative = int((numbers < 0).sum().sum())
    checks.append(make_check(s, "Negative values in numeric columns", 0, negative))

    # Bachelor's degree or higher, as % of people age 25 and over.
    degree_sum = numbers[["B15003_022E", "B15003_023E", "B15003_024E", "B15003_025E"]].sum(axis=1)
    bach_pct = degree_sum / numbers["B15003_001E"] * 100
    outside_0_100 = int(((bach_pct < 0) | (bach_pct > 100) | bach_pct.isna()).sum())
    checks.append(make_check(s, "Bachelor's+ % outside 0 to 100", 0, outside_0_100))

    # Build a small summary of each numeric column for the report.
    summary_rows = []
    for col in ACS_NUMERIC_COLUMNS:
        values = numbers[col]
        summary_rows.append([col, fmt_num(float(values.min())), fmt_num(float(values.max())),
                             fmt_num(float(values.mean()))])
    acs = acs.assign(bach_pct=bach_pct)
    low = acs.loc[acs["bach_pct"].idxmin()]
    high = acs.loc[acs["bach_pct"].idxmax()]
    bach_text = (
        f"Bachelor's degree or higher (% of age 25+): "
        f"min {low['bach_pct']:.1f}% ({low['NAME']}), "
        f"max {high['bach_pct']:.1f}% ({high['NAME']}), "
        f"median {acs['bach_pct'].median():.1f}%"
    )
    return checks, missing_fips, extra_fips, summary_rows, bach_text


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------
def build_report(files, scan, cfpb_checks, missing_months, other_products,
                 other_states, acs_result, seconds):
    """Put every section together into one plain-text report string."""
    acs_checks, missing_fips, extra_fips, acs_summary, bach_text = acs_result
    all_checks = cfpb_checks + acs_checks
    flagged = [c for c in all_checks if c["status"] == "FLAG"]
    summary = f"{len(all_checks)} checks, {len(all_checks) - len(flagged)} passed, {len(flagged)} flagged"
    total = scan["total_rows"]
    c = scan["counts"]

    lines = []
    bar = "=" * 78
    lines += [
        bar,
        "RAW DATA BACKTEST: CFPB complaints CSVs and Census ACS CSV",
        bar,
        f"Run date:        {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"Script:          scripts/backtest_csv.py",
        f"CFPB folder:     data/staging/cfpb ({len(files)} files matching cfpb_*.csv)",
        f"ACS file:        data/staging/acs_raw.csv",
        f"Study period:    {START_DATE} to {END_DATE}",
        f"Observed dates:  {scan['min_date']} to {scan['max_date']} (date_received)",
        f"Rows read:       {total:,}",
        f"Run time:        {seconds:.1f} seconds",
        f"Flag rule:       |% diff| > {FLAG_THRESHOLD_PCT}% (or any nonzero value when 0 is expected)",
        "",
        f"SUMMARY: {summary}",
        "",
        "Note: the reference counts are a CFPB API snapshot checked on 2026-12-06",
        "(see CLAUDE.md). The CFPB can revise or remove historical records, so small",
        "differences can be real changes in the source, not errors in our files.",
        "The blank-state reference (24,900) is approximate.",
        "",
    ]

    if flagged:
        lines.append("FLAGGED CHECKS")
        lines.append(checks_table(flagged))
    else:
        lines.append("FLAGGED CHECKS: none")
    lines.append("")

    # One table per section, in the order the checks were made.
    sections = []
    for check in all_checks:
        if check["section"] not in sections:
            sections.append(check["section"])
    for section in sections:
        lines.append(bar)
        lines.append(section.upper())
        lines.append(bar)
        lines.append(checks_table([x for x in all_checks if x["section"] == section]))
        lines.append("")

        # Extra detail under some sections.
        if section == "Files and dates" and missing_months:
            lines.append("Missing months: " + ", ".join(f"{y}-{m:02d}" for y, m in missing_months))
            lines.append("")
        if section == "Products" and other_products:
            lines.append("Products not in the reference list:")
            lines.append(counter_table("Product", Counter(other_products)))
            lines.append("")
        if section == "Territory and military codes" and other_states:
            lines.append("Other unexpected state values:")
            lines.append(counter_table("State", Counter(other_states)))
            lines.append("")
        if section == "ACS":
            if missing_fips:
                lines.append("Missing FIPS: " + ", ".join(missing_fips))
            if extra_fips:
                lines.append("Unexpected FIPS: " + ", ".join(extra_fips))
            lines.append(format_table(["Column", "Min", "Max", "Mean"], acs_summary,
                                      right_align={1, 2, 3}))
            lines.append("")
            lines.append(bach_text)
            lines.append("")

    # Informational counts (no reference value, so not pass/fail).
    lines += [bar, "INFORMATIONAL COUNTS (no reference value)", bar]
    lines.append(format_table(
        ["Measure", "Count", "% of rows"],
        [
            ["Blank sub_product", f"{scan['blank_sub_product']:,}", f"{scan['blank_sub_product'] / total * 100:.3f}%"],
            ["Blank issue", f"{scan['blank_issue']:,}", f"{scan['blank_issue'] / total * 100:.3f}%"],
            ["Blank company", f"{scan['blank_company']:,}", f"{scan['blank_company'] / total * 100:.3f}%"],
            ["Blank tags", f"{c['tags'].get('', 0):,}", f"{c['tags'].get('', 0) / total * 100:.3f}%"],
            ["Blank timely", f"{c['timely'].get('', 0):,}", f"{c['timely'].get('', 0) / total * 100:.3f}%"],
            ["Blank submitted_via", f"{c['submitted_via'].get('', 0):,}", f"{c['submitted_via'].get('', 0) / total * 100:.3f}%"],
            ["Distinct companies (non-blank)", f"{len([k for k in c['companies'] if k != '']):,}", ""],
            ["Distinct state values (incl. blank)", f"{len(c['states']):,}", ""],
            ["Distinct products", f"{len(c['products']):,}", ""],
        ],
        right_align={1, 2},
    ))
    lines.append("")
    lines.append("Rows per year (from date_received):")
    lines.append(counter_table("Year", c["years"], total, sort_by_count=False))
    lines.append("")
    lines.append("timely:")
    lines.append(counter_table("Value", c["timely"], total))
    lines.append("")
    lines.append("submitted_via:")
    lines.append(counter_table("Channel", c["submitted_via"], total))
    lines.append("")
    lines.append("company_response:")
    lines.append(counter_table("Response", c["company_response"], total))
    lines.append("")
    lines.append("All tag values (exact text):")
    lines.append(counter_table("Tags", c["tags"], total))
    lines.append("")

    # Per-file detail so a reviewer can see every month was included.
    lines += [bar, "PER-FILE DETAIL", bar]
    file_table = [
        [f["file"], f"{f['rows']:,}", str(f["min"]), str(f["max"]), f"{f['outside']:,}"]
        for f in scan["file_rows"]
    ]
    file_table.append(["TOTAL", f"{total:,}", str(scan["min_date"]), str(scan["max_date"]),
                       f"{sum(f['outside'] for f in scan['file_rows']):,}"])
    lines.append(format_table(
        ["File", "Rows", "Min date", "Max date", "Rows outside month"],
        file_table,
        right_align={1, 4},
    ))
    lines.append("")
    lines.append(f"SUMMARY: {summary}")
    return "\n".join(lines) + "\n", summary, flagged


def main() -> None:
    started = time.perf_counter()

    files = sorted(CFPB_DIR.glob("cfpb_*.csv"))
    if not files:
        raise SystemExit(f"No cfpb_*.csv files found in {CFPB_DIR}")
    print(f"Found {len(files)} CFPB files in {CFPB_DIR.relative_to(REPO_ROOT)}")

    scan = scan_cfpb_files(files)
    cfpb_checks, missing_months, other_products, other_states = build_cfpb_checks(files, scan)
    acs_result = build_acs_checks()

    seconds = time.perf_counter() - started
    report, summary, flagged = build_report(
        files, scan, cfpb_checks, missing_months, other_products,
        other_states, acs_result, seconds,
    )

    REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)
    REPORT_FILE.write_text(report, encoding="utf-8")

    print()
    print(f"SUMMARY: {summary}")
    for c in flagged:
        print(f"  FLAG  {c['section']} / {c['name']}: expected {fmt_num(c['expected'])}, "
              f"observed {fmt_num(c['observed'])}, diff {c['abs_diff']:+,} ({fmt_pct(c['pct_diff'])})")
    print(f"Report saved to {REPORT_FILE.relative_to(REPO_ROOT)}")
    print(f"Run time: {seconds:.1f} seconds")


if __name__ == "__main__":
    main()
