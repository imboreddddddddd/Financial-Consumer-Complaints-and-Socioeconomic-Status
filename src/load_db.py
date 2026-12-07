"""
Rebuild the database from scratch:
  1. Create the database and tables, and add the state records.
  2. Download Census data, load it, and prepare state demographics.
  3. Download CFPB complaints, load them, and prepare the complaints table.
  4. Create the analysis views, then the stored programs (functions,
     procedures, triggers, event and the audit table).

WARNING: This deletes and rebuilds all tables in the database named by
DB_NAME in .env (default consumer_complaints). The SQL files have no USE
lines, so they always run against that one database.

Run from the repo root:
    python src/load_db.py                    full rebuild, downloads missing files
    python src/load_db.py --skip-download    rebuild using existing files in data/staging
    python src/load_db.py --skip-download --cfpb-dir data/staging/cfpb_sample
                                             load a small sample folder of CFPB files
    python src/load_db.py --skip-views       do every step except creating the views
                                             and stored programs
    python src/load_db.py --skip-acs         skip the Census steps (no acs_raw.csv yet);
                                             state_demographics stays empty
"""
import argparse
import re
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine
from pymysql.constants import CLIENT

import config

SRC_DIR = Path(__file__).resolve().parent


DELIMITER_LINE = re.compile(r"^\s*DELIMITER\s+(\S+)\s*$", re.IGNORECASE | re.MULTILINE)

# A USE line would switch to another database in the middle of a file.
USE_LINE = re.compile(r"^\s*USE\s+\S+", re.IGNORECASE | re.MULTILINE)

# Database names we accept: letters, digits and underscores only. This keeps
# the name safe to put inside a CREATE DATABASE statement.
DB_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_]+$")


def checked_database_name() -> str:
    """Return config.DB_NAME, or stop with an error if it has unsafe characters."""
    name = config.DB_NAME
    if not DB_NAME_PATTERN.fullmatch(name) or len(name) > 64:
        raise SystemExit(
            f"\nERROR: DB_NAME={name!r} is not allowed. Use only letters, digits and\n"
            "underscores (at most 64 characters), for example consumer_complaints."
        )
    return name


def create_database() -> None:
    """
    Create the database named by DB_NAME in .env if it does not exist yet.

    This is the same statement as sql/create_database.sql, but with the name
    taken from config, so a test name in .env never touches consumer_complaints.
    The name is checked first and wrapped in backticks.
    """
    name = checked_database_name()
    statement = (
        f"CREATE DATABASE IF NOT EXISTS `{name}` "
        "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
    )
    print(f"\n--- create database `{name}` on {config.DB_HOST}:{config.DB_PORT}")
    engine = create_engine(config.database_url(include_database=False))
    connection = engine.raw_connection()
    try:
        connection.cursor().execute(statement)
        connection.commit()
    finally:
        connection.close()
        engine.dispose()


def split_on_delimiters(sql: str) -> list[str]:
    """
    Split a SQL file that uses mysql-client DELIMITER lines (used for stored
    procedures, functions and triggers) into pieces MySQL can run.

    DELIMITER is a mysql-client command, not SQL, so the server would reject it.
    Text written under the normal ';' delimiter is kept as one piece (MySQL runs
    it with MULTI_STATEMENTS). Text under another delimiter such as '$$' is cut
    on that delimiter, so each CREATE PROCEDURE / FUNCTION / TRIGGER is one piece.
    A file with no DELIMITER lines comes back unchanged as a single piece.
    """
    pieces = []
    delimiter = ";"
    position = 0
    for match in list(DELIMITER_LINE.finditer(sql)) + [None]:
        block = sql[position:match.start()] if match else sql[position:]
        if delimiter == ";":
            pieces.append(block)
        else:
            pieces.extend(block.split(delimiter))
        if match:
            delimiter = match.group(1)
            position = match.end()
    # Drop pieces that hold only whitespace or comments.
    return [piece for piece in pieces if re.sub(r"--[^\n]*|\s+", "", piece)]


def run_sql_file(file_name: str) -> None:
    """Run every statement in a file from the sql folder and print any results."""
    print(f"\n--- sql/{file_name}")
    sql = (config.SQL_DIR / file_name).read_text(encoding="utf-8")

    # Safety check: the connection below already points at DB_NAME. A USE
    # line in a file would quietly switch to a different database.
    without_comments = re.sub(r"--[^\n]*", "", sql)
    if USE_LINE.search(without_comments):
        raise SystemExit(
            f"\nERROR: sql/{file_name} contains a USE statement. Remove it: load_db.py\n"
            "already connects to the database named by DB_NAME in .env."
        )

    # MULTI_STATEMENTS lets MySQL run the whole file at once and handle comments itself.
    engine = create_engine(
        config.database_url(include_database=True),
        connect_args={"client_flag": CLIENT.MULTI_STATEMENTS},
    )
    connection = engine.raw_connection()
    try:
        cursor = connection.cursor()
        # Most files are one piece. Files with DELIMITER lines are run piece by piece.
        for piece in split_on_delimiters(sql):
            cursor.execute(piece)
            while True:
                if cursor.description:
                    columns = [column[0] for column in cursor.description]
                    print(" | ".join(columns))
                    for row in cursor.fetchall():
                        print(" | ".join(str(value) for value in row))
                if not cursor.nextset():
                    break
        connection.commit()
    finally:
        connection.close()
        engine.dispose()


def run_script(file_name: str, extra_args: list[str] | None = None) -> None:
    """Run one of the Python scripts in this folder, with optional command-line arguments."""
    print(f"\n--- src/{file_name}")
    command = [sys.executable, str(SRC_DIR / file_name)] + (extra_args or [])
    subprocess.run(command, check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Rebuild the database from scratch.")
    parser.add_argument(
        "--skip-download", action="store_true",
        help="do not call the Census or CFPB APIs; use the files already in data/staging",
    )
    parser.add_argument(
        "--cfpb-dir", default=None,
        help="folder of CFPB CSV files to load (passed to load_cfpb.py --in-dir); "
             "default is data/staging/cfpb",
    )
    parser.add_argument(
        "--skip-acs", action="store_true",
        help="skip census_client.py, load_acs.py and insert_state_demographics.sql "
             "(use this until data/staging/acs_raw.csv exists)",
    )
    parser.add_argument(
        "--skip-views", action="store_true",
        help="do not run create_views.sql or create_stored_programs.sql "
             "(useful while the views are being rewritten)",
    )
    args = parser.parse_args()

    create_database()
    run_sql_file("create_schema.sql")
    run_sql_file("insert_states.sql")

    acs_file = config.STAGING_DIR / "acs_raw.csv"
    if args.skip_acs:
        print(
            "\n--- WARNING: skipping the Census steps (--skip-acs).\n"
            "    state_demographics will be EMPTY, so the per-capita views\n"
            "    (v_state_complaint_rates, v_state_product_mix) will return no rows."
        )
    else:
        if not args.skip_download:
            run_script("census_client.py")
        if not acs_file.exists():
            raise SystemExit(
                f"\nERROR: {acs_file} does not exist, so the Census data cannot be loaded.\n"
                "Run src/census_client.py with a CENSUS_API_KEY in .env, or rerun this\n"
                "script with --skip-acs to load everything else without demographics."
            )
        run_script("load_acs.py")
        run_sql_file("insert_state_demographics.sql")

    if not args.skip_download:
        run_script("cfpb_client.py")
    cfpb_args = ["--in-dir", args.cfpb_dir] if args.cfpb_dir else []
    run_script("load_cfpb.py", cfpb_args)
    run_sql_file("insert_complaints.sql")

    if args.skip_views:
        print("\n--- skipping sql/create_views.sql and sql/create_stored_programs.sql (--skip-views)")
    else:
        run_sql_file("create_views.sql")
        # Procedures use v_state_complaint_rates, so they come after the views.
        run_sql_file("create_stored_programs.sql")


if __name__ == "__main__":
    main()
