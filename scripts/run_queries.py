"""
Run the 15 research queries and save their results.

This script reads queries/queries.sql, splits it into its 15 queries using
the "-- Qn." header comments, runs each query against the database named in
.env, and saves:
    outputs/q01.csv ... outputs/q15.csv   full result of each query
    outputs/queries_results.md            for each query: number, English
                                          question, row count, run time and
                                          a Markdown table of the first 15 rows

Run from the repo root:
    .venv/bin/python scripts/run_queries.py
    .venv/bin/python scripts/run_queries.py --only 3 8   (run some queries)

The session is set to READ ONLY, so the script cannot change any data.
The USE line at the top of queries.sql is skipped: the connection already
uses DB_NAME from .env.
"""
import argparse
import csv
import re
import sys
import time
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import pymysql

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))
import config  # noqa: E402

QUERIES_FILE = REPO_ROOT / "queries" / "queries.sql"
OUTPUT_DIR = REPO_ROOT / "outputs"
MARKDOWN_FILE = OUTPUT_DIR / "queries_results.md"
PREVIEW_ROWS = 15
EXPECTED_QUERIES = 15

HEADER_RE = re.compile(r"^-- Q(\d+)\.\s*(.*)$", re.MULTILINE)


def split_queries(text):
    """Return a list of dicts: number, question, description, sql.

    A query starts at its "-- Qn." line and ends just before the next one.
    The dashed separator line that opens the next block is removed.
    The question is the header text plus any continuation lines up to the
    first line that ends with "?".
    """
    matches = list(HEADER_RE.finditer(text))
    queries = []
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        block = text[m.start():end]
        # Drop trailing blank lines and the "-- ----" line of the next header.
        lines = block.rstrip().splitlines()
        while lines and (lines[-1].strip() == "" or re.fullmatch(r"--\s*-+", lines[-1].strip())):
            lines.pop()
        block = "\n".join(lines)

        # Question text: header line, plus continuation comment lines.
        question = m.group(2).strip()
        comment_lines = [ln[2:].strip() for ln in lines[1:] if ln.startswith("--")]
        k = 0
        while not question.endswith("?") and k < len(comment_lines) and comment_lines[k]:
            question += " " + comment_lines[k]
            k += 1

        # SQL = the block without its leading comment lines.
        sql_lines = [ln for ln in lines if not ln.lstrip().startswith("--")]
        sql = "\n".join(sql_lines).strip().rstrip(";").strip()
        queries.append({"number": int(m.group(1)), "question": question, "sql": sql})
    return queries


def connect():
    con = pymysql.connect(host=config.DB_HOST, port=config.DB_PORT, user=config.DB_USER,
                          password=config.DB_PASSWORD, database=config.DB_NAME,
                          charset="utf8mb4")
    with con.cursor() as cur:
        cur.execute("SET SESSION TRANSACTION READ ONLY")
    return con


def cell_text(value):
    """Text for a CSV or Markdown cell (no float noise, empty for NULL)."""
    if value is None:
        return ""
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, float):
        return repr(value)
    return str(value)


def markdown_table(columns, rows):
    def esc(s):
        return s.replace("|", "\\|")
    out = ["| " + " | ".join(esc(c) for c in columns) + " |",
           "|" + "|".join("---" for _ in columns) + "|"]
    for r in rows:
        out.append("| " + " | ".join(esc(cell_text(v)) for v in r) + " |")
    return "\n".join(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--only", type=int, nargs="*", help="query numbers to run")
    args = parser.parse_args()

    queries = split_queries(QUERIES_FILE.read_text())
    numbers = [q["number"] for q in queries]
    if numbers != list(range(1, EXPECTED_QUERIES + 1)):
        sys.exit(f"Expected Q1..Q{EXPECTED_QUERIES} in order, found {numbers}")
    if args.only:
        queries = [q for q in queries if q["number"] in args.only]

    OUTPUT_DIR.mkdir(exist_ok=True)
    con = connect()
    results = []
    try:
        for q in queries:
            start = time.time()
            with con.cursor() as cur:
                cur.execute(q["sql"])
                columns = [d[0] for d in cur.description]
                rows = cur.fetchall()
            seconds = time.time() - start
            csv_path = OUTPUT_DIR / f"q{q['number']:02d}.csv"
            with csv_path.open("w", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(columns)
                writer.writerows([[cell_text(v) for v in r] for r in rows])
            results.append({**q, "columns": columns, "rows": rows, "seconds": seconds,
                            "csv": csv_path})
            print(f"Q{q['number']:>2}: {len(rows):>3} rows, {seconds:6.2f} s -> "
                  f"{csv_path.relative_to(REPO_ROOT)}")
    finally:
        con.close()

    if args.only:
        print("--only given: outputs/queries_results.md not rewritten")
        return

    md = [
        "# Research query results",
        "",
        f"Generated {datetime.now():%Y-%m-%d %H:%M} by `scripts/run_queries.py` from "
        f"`queries/queries.sql`, run against `{config.DB_NAME}` on "
        f"{config.DB_HOST}:{config.DB_PORT}.",
        "",
        "Data: CFPB complaints received 2020-01-01 to 2024-12-31 joined to Census ACS "
        "2020-2024 5-year state estimates. Rates per 1,000 residents cover the full "
        "five years (divide by 5 for a yearly rate).",
        "",
        "Reminder: complaints show who files, not who is harmed.",
        "",
        "| Query | Rows | Seconds | CSV |",
        "|---|---|---|---|",
    ]
    for r in results:
        md.append(f"| Q{r['number']} | {len(r['rows'])} | {r['seconds']:.2f} | "
                  f"`outputs/{r['csv'].name}` |")
    md.append("")
    for r in results:
        shown = min(PREVIEW_ROWS, len(r["rows"]))
        md += [
            f"## Q{r['number']}. {r['question']}",
            "",
            f"Rows: {len(r['rows'])}. Run time: {r['seconds']:.2f} s. "
            f"Full result: `outputs/{r['csv'].name}`."
            + (f" Showing the first {shown} rows." if len(r["rows"]) > PREVIEW_ROWS else ""),
            "",
            markdown_table(r["columns"], r["rows"][:PREVIEW_ROWS]),
            "",
        ]
    MARKDOWN_FILE.write_text("\n".join(md))
    print(f"Saved {MARKDOWN_FILE.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
