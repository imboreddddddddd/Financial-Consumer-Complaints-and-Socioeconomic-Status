"""
Call the two read-only stored procedures and save their results as Markdown.

    CALL sp_state_profile('GA');
    CALL sp_compare_category_by_income('Debt collection');

Output: outputs/procedures_demo.md (every result set of each call as a
Markdown table, with the run time).

Run from the repo root:
    .venv/bin/python scripts/run_procedures_demo.py

The session is READ ONLY. Only these two procedures are called; they run
SELECT statements only. sp_reassign_company_response is never called here
because it changes data.
"""
import sys
import time
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import pymysql

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))
import config  # noqa: E402

OUTPUT_FILE = REPO_ROOT / "outputs" / "procedures_demo.md"

CALLS = [
    ("sp_state_profile", "GA",
     ["Demographics, complaint rate and rank", "Product category mix vs national (the 52 places with Census data)",
      "Company response mix", "Top 5 companies"]),
    ("sp_compare_category_by_income", "Debt collection",
     ["Debt collection share and rate by median-income quartile"]),
]


def cell(v):
    if v is None:
        return "NULL"
    if isinstance(v, Decimal):
        return format(v, "f")
    return str(v).replace("|", "\\|")


def md_table(columns, rows):
    out = ["| " + " | ".join(columns) + " |", "|" + "|".join("---" for _ in columns) + "|"]
    out += ["| " + " | ".join(cell(v) for v in r) + " |" for r in rows]
    return "\n".join(out)


def main():
    con = pymysql.connect(host=config.DB_HOST, port=config.DB_PORT, user=config.DB_USER,
                          password=config.DB_PASSWORD, database=config.DB_NAME, charset="utf8mb4")
    md = ["# Stored procedure demo", "",
          f"Generated {datetime.now():%Y-%m-%d %H:%M} by `scripts/run_procedures_demo.py` against "
          f"`{config.DB_NAME}` on {config.DB_HOST}:{config.DB_PORT} (read-only session).", "",
          "Rates per 1,000 residents cover all five years 2020-2024. "
          "Complaints show who files, not who is harmed.", ""]
    try:
        with con.cursor() as cur:
            cur.execute("SET SESSION TRANSACTION READ ONLY")
            for proc, arg, titles in CALLS:
                start = time.time()
                cur.execute(f"CALL {proc}(%s)", (arg,))
                sets = []
                while True:
                    if cur.description:
                        sets.append(([d[0] for d in cur.description], cur.fetchall()))
                    if not cur.nextset():
                        break
                seconds = time.time() - start
                md += [f"## CALL {proc}('{arg}')", "",
                       f"{len(sets)} result set(s), {seconds:.2f} s.", ""]
                for i, (cols, rows) in enumerate(sets):
                    title = titles[i] if i < len(titles) else f"Result set {i + 1}"
                    md += [f"### {i + 1}. {title}", "", md_table(cols, rows), ""]
                print(f"CALL {proc}('{arg}'): {len(sets)} result sets, {seconds:.2f} s")
    finally:
        con.close()
    OUTPUT_FILE.parent.mkdir(exist_ok=True)
    OUTPUT_FILE.write_text("\n".join(md))
    print(f"Saved {OUTPUT_FILE.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
