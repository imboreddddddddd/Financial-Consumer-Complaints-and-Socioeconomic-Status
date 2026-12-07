"""
Download state-level ACS 5-year estimates from the Census API
and save the data to data/staging/acs_raw.csv.

Run from the repo root: python src/census_client.py
"""
import sys

import pandas as pd
import requests

import config

# Variables from the Census detailed tables (B tables)
DETAILED_VARIABLES = [
    "B01003_001E",  # total population
    "B19013_001E",  # median household income
    "B15003_001E",  # total adults age 25+
    "B15003_022E",  # bachelor's degree
    "B15003_023E",  # master's degree
    "B15003_024E",  # professional school degree
    "B15003_025E",  # doctorate degree
]

# Variables from the Census subject tables (S tables)
SUBJECT_VARIABLES = [
    "S1701_C03_001E",  # poverty rate
    "S2301_C04_001E",  # unemployment rate
]

BASE_URL = f"https://api.census.gov/data/{config.ACS_YEAR}/acs/acs5"
OUTPUT_FILE = config.STAGING_DIR / "acs_raw.csv"


def request_table(url: str, variables: list[str]) -> pd.DataFrame:
    """
    Request Census data and return it as a dataframe.
    """
    params = {
        "get": ",".join(["NAME"] + variables),
        "for": "state:*",
    }
    # The key is optional. The Census API allows a small number of requests
    # without one, so we only send it when it is set in .env.
    if config.CENSUS_API_KEY:
        params["key"] = config.CENSUS_API_KEY
    try:
        # allow_redirects=False: when the key is missing or invalid, the Census API
        # redirects to an HTML help page instead of returning an error code.
        response = requests.get(url, params=params, timeout=30, allow_redirects=False)
        response.raise_for_status()
    except requests.RequestException as error:
        # Do not print the error itself, because the URL can contain the API key.
        raise SystemExit(f"Census API request failed ({type(error).__name__}) for {url}")

    if response.is_redirect or response.headers.get("x-datawebapi-keyerror"):
        raise SystemExit(
            "The Census API rejected the request because the API key is missing or invalid. "
            "Get a free key at https://api.census.gov/data/key_signup.html and set "
            "CENSUS_API_KEY in your .env file."
        )

    # The first row contains the column names; the remaining rows contain the data.
    try:
        rows = response.json()
    except ValueError:
        raise SystemExit(f"The Census API did not return JSON for {url}")
    return pd.DataFrame(rows[1:], columns=rows[0])


def fetch_acs_states() -> pd.DataFrame:
    """
    Get all required Census variables for each state.
    """
    if not config.CENSUS_API_KEY:
        print("Note: CENSUS_API_KEY is not set, so requests are sent without a key.")

    detailed = request_table(BASE_URL, DETAILED_VARIABLES)
    subject = request_table(f"{BASE_URL}/subject", SUBJECT_VARIABLES)

    # Combine both tables using the state name and state code.
    combined = detailed.merge(subject, on=["NAME", "state"], how="inner", validate="one_to_one")

    if len(combined) != len(detailed) or len(combined) != len(subject):
        raise SystemExit("The two Census tables did not line up by state.")

    columns = ["state", "NAME"] + DETAILED_VARIABLES + SUBJECT_VARIABLES
    return combined[columns]


def main() -> None:
    table = fetch_acs_states()
    config.STAGING_DIR.mkdir(parents=True, exist_ok=True)
    table.to_csv(OUTPUT_FILE, index=False)
    print(f"Saved {len(table)} states to {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
