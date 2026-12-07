"""
Load the Census data from acs_raw.csv into the stg_acs table.

Run from the repo root: python src/load_acs.py
"""
import pandas as pd
from sqlalchemy import create_engine, text

import config

INPUT_FILE = config.STAGING_DIR / "acs_raw.csv"


def main() -> None:
    # Read all columns as text to preserve the original values.
    table = pd.read_csv(INPUT_FILE, dtype=str)

    # Label the rows with the ACS period from config.py, so the SQL can read the
    # label from stg_acs instead of typing it a second time (known problem 8).
    # stg_acs must have a data_period column for this insert to work.
    table["data_period"] = config.ACS_DATA_PERIOD_LABEL

    engine = create_engine(config.database_url())
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE TABLE stg_acs"))
        table.to_sql("stg_acs", connection, if_exists="append", index=False)

    print(f"Loaded {len(table)} rows into stg_acs")


if __name__ == "__main__":
    main()
