# sql/ -- Database Definition

The SQL files below are listed in the order they run.
`../src/load_db.py` runs them automatically and loads the raw API data into the `stg_*` (staging) tables where needed.

| File | Purpose |
|---|---|
| `create_database.sql` | Creates the database. Human-readable version for Workbench: `load_db.py` runs the same statement itself, using `DB_NAME` from `.env`. |
| `create_schema.sql` | Creates the 15 final tables, 2 staging tables, keys, indexes, CHECK rules and column comments. Drops existing tables (including `complaint_response_audit`) and views first. |
| `insert_states.sql` | Fills `regions`, `divisions` and `states` (50 states, DC, territories, freely associated states and military codes). Safe to rerun. |
| `insert_state_demographics.sql` | Cleans the Census data in `stg_acs` and loads it into `state_demographics` in one transaction |
| `insert_complaints.sql` | Cleans the CFPB data in `stg_complaints`, fills the lookup tables, then loads `complaints` and `complaint_tags` in one transaction. Ends with a reconciliation report. |
| `create_views.sql` | Creates views for analysis |
| `create_stored_programs.sql` | Creates the audit table (16th table), the function, procedures, triggers and event |

## Which database the files use

The SQL files have no `USE` line. `load_db.py` creates the database named by `DB_NAME` in `.env` (default `consumer_complaints`; only letters, digits and underscores are accepted) and connects to it, so every file runs against that database. Setting `DB_NAME=cc_test` loads `cc_test` and leaves `consumer_complaints` alone. `load_db.py` refuses to run a SQL file that contains a `USE` line.

To run a file by hand in MySQL Workbench, select the database first (double-click it in the schema list).

`queries/queries.sql` is the exception: it is the standalone submission file, so it starts with `USE consumer_complaints;`. Change that line if you loaded a different database.

## Full load order (`load_db.py`)

1. Create the database (`DB_NAME`)
2. `create_schema.sql` (drops and recreates every table)
3. `insert_states.sql`
4. `src/census_client.py` (skipped with `--skip-download`), `src/load_acs.py`, `insert_state_demographics.sql` (all skipped with `--skip-acs`)
5. `src/cfpb_client.py` (skipped with `--skip-download`), `src/load_cfpb.py`, `insert_complaints.sql`
6. `create_views.sql`, then `create_stored_programs.sql` (the procedures use the views; both skipped with `--skip-views`)

## If a step fails

- `insert_complaints.sql` empties the final complaint and lookup tables with `TRUNCATE` before its transaction starts. `TRUNCATE` saves right away and cannot be rolled back. Everything after it is one transaction, so a failure never leaves a half-loaded table, but **if this step fails, the final tables are left empty**. Fix the error and rerun `load_db.py`.
  - Why not `DELETE` inside the transaction? A full rebuild always runs `create_schema.sql` first, which drops every table, so there is no old data left to protect. Deleting about 5.7 million rows inside one transaction would be much slower and fill the undo log for no benefit.
- `insert_state_demographics.sql` (52 rows) runs its `DELETE` and `INSERT` in one transaction, so if the insert fails the previous rows are kept.
- Any other failure stops `load_db.py` with the error; rerun it after fixing the cause.

Useful `load_db.py` options:

| Option | What it does |
|---|---|
| `--skip-download` | Use the CSV files already in `data/staging` instead of calling the APIs |
| `--cfpb-dir DIR` | Load CFPB CSVs from another folder (for example `data/staging/cfpb_sample`) |
| `--skip-acs` | Skip the Census steps when `data/staging/acs_raw.csv` does not exist yet. `state_demographics` stays empty, so the per-capita views return no rows. |
| `--skip-views` | Do every step except `create_views.sql` and `create_stored_programs.sql` |

## Tables

```
regions 1--< divisions 1--< states 1--< state_demographics
                               states 1--< complaints
product_categories 1--< products 1--< sub_products 1--< complaints
issues, companies, submission_channels, company_responses, public_responses 1--< complaints
complaints 1--< complaint_tags >--1 tags
complaints 1--< complaint_response_audit >--1 company_responses (old and new response)
```

16 final tables (the 15 above plus `complaint_response_audit`) and 2 staging tables.

| Table | One row per | Rows (sample Jan-Feb 2020) |
|---|---|---|
| `regions` | Census region | 4 |
| `divisions` | Census division | 9 |
| `states` | place code a complaint can have | 63 |
| `state_demographics` | state and Census data period | 52 once `acs_raw.csv` is loaded |
| `product_categories` | stable product group | 9 |
| `products` | CFPB product name | 9 |
| `sub_products` | product and sub-product pair | 48 |
| `issues` | issue and sub-issue pair | 213 |
| `companies` | company | 1,664 |
| `submission_channels` | submission channel | 6 |
| `company_responses` | company response type | 4 |
| `public_responses` | public response statement | 10 |
| `tags` | single tag value | 2 |
| `complaints` | complaint | 51,473 |
| `complaint_tags` | complaint and tag pair | 7,213 |
| `complaint_response_audit` | change to a complaint's company response | 0 until a response is changed |
| `stg_acs` | raw Census row (staging) | 52 once `acs_raw.csv` is loaded |
| `stg_complaints` | raw CFPB row (staging) | 51,473 |

## How the cleaning works

- Only complaints received from 2020-01-01 to 2024-12-31 are loaded.
- Timestamps such as `2020-01-01T00:10:33.000Z` become dates (`2020-01-01`).
- Blank product, sub-product, issue, sub-issue or company becomes `Not specified`, because those foreign keys cannot be NULL.
- Blank submission channel, company response or public response becomes NULL.
- State: codes in the `states` table are kept, `UNITED STATES MINOR OUTLYING ISLANDS` becomes `UM`, and anything else (mostly blanks) becomes NULL. A complaint is never dropped because of its state.
- Territories (PR, VI, GU, AS, MP, UM), freely associated states (MH, FM, PW) and military codes (AA, AE, AP) are rows in `states`. Only the 50 states, DC and Puerto Rico have Census demographics, so the others are kept in `complaints` but left out of per-capita results.
- Tag lists such as `Older American, Servicemember` become one `complaint_tags` row per tag. The `tags` table and `complaint_tags` use the same split (cut on commas, trim each item), so odd spacing such as `Older American ,  Servicemember` still gives 2 rows. Empty items are skipped.
- Company names that differ only in upper/lower case or accents are merged into one company on purpose, because `company_name` uses the case-insensitive collation `utf8mb4_unicode_ci` (for example `OneMain Finance Corporation` and `ONEMAIN FINANCE CORPORATION`; 7 such merges in the full 2020-2024 data, 5,887 raw spellings stored as 5,880 companies). The stored spelling is the one used by the most complaints (ties: alphabetical), so it is the same on every rebuild. No complaint is lost. Issues and products have no case variants in the data.
- Every lookup join is a LEFT JOIN, so a missing lookup can never silently drop a complaint. The reconciliation at the end of `insert_complaints.sql` should show `missing_complaints = 0`.
- If a complaint_id appears twice in staging it is loaded once (`duplicate_staging_rows` in the reconciliation shows how many copies were skipped).
- The study period (2020-01-01 to 2024-12-31) is typed in several places: `src/config.py` (`COMPLAINT_START_DATE`, `COMPLAINT_END_DATE`, used by the download), every date filter in `insert_complaints.sql`, and the CHECK rule `chk_complaints_date` in `create_schema.sql`. If the period changes, edit all of them together. The Census period label is typed only once, in `config.py` (`ACS_DATA_PERIOD_LABEL`).

## Product categories

The CFPB renamed some products during 2020-2024. `product_categories` groups the old and new names so trends can be compared across years:

| Category | Product names |
|---|---|
| Credit reporting | Credit reporting or other personal consumer reports; Credit reporting, credit repair services, or other personal consumer reports |
| Credit card or prepaid card | Credit card or prepaid card; Credit card; Prepaid card |
| Payday, title, or personal loan | Payday loan, title loan, or personal loan; Payday loan, title loan, personal loan, or advance loan |
| (every other product) | its own name |

## Views for analysis

Use these views for analysis instead of joining the tables by hand. They use names instead of ID numbers.

| View | One row per | Includes | Use it for |
|---|---|---|---|
| `v_state_complaint_rates` | state | places with demographics (52) | Comparing complaint rates per 1,000 residents with income, poverty, education and unemployment |
| `v_state_product_mix` | state and product (with category) | places with demographics (52) | Comparing product counts, shares and rates across states |
| `v_state_company_responses` | state and company response | every recognised place code (filter on `jurisdiction_type`) | Comparing company responses across states |
| `v_complaints_detail` | complaint | every complaint, including no state | Looking up complaints with every name filled in |

If `state_demographics` ever holds more than one `data_period`, the per-capita views return one row per state per period. Filter on `data_period` to pick one.

## Stored programs (`create_stored_programs.sql`)

| Object | Name | What it does |
|---|---|---|
| Table | `complaint_response_audit` | History of changes to `complaints.response_id`, filled by the trigger below |
| Function | `fn_rate_per_1000(complaint_count, population)` | Complaints per 1,000 people, rounded to 3 decimals. NULL if an input is NULL or population <= 0 |
| Procedure | `sp_state_profile(state)` | Four result sets for one state: demographics, rate and rank; product category mix vs the 52 places with Census data; company response mix; top 5 companies |
| Procedure | `sp_compare_category_by_income(category)` | One product category's share and rate per 1,000 residents in each median-income quartile |
| Procedure | `sp_reassign_company_response(complaint_id, response, timely)` | Changes one complaint's company response (and optionally the timely flag) in a transaction; rolls back on any error |
| Procedure | `sp_validate_demographics(...)` | Shared value checks called by the two demographics triggers |
| Trigger | `trg_complaints_response_audit` | AFTER UPDATE on `complaints`: writes an audit row when `response_id` changes |
| Trigger | `trg_demographics_before_insert` | BEFORE INSERT on `state_demographics`: rejects impossible values |
| Trigger | `trg_demographics_before_update` | BEFORE UPDATE on `state_demographics`: rejects impossible values |
| Event | `ev_purge_old_response_audit` | Daily: deletes audit rows older than 2 years (needs the event scheduler, on by default) |

Rerunning the file drops and recreates every object, so audit rows are lost on rerun.

## Data dictionary

These descriptions are also saved as table and column comments in MySQL and can be viewed in MySQL Workbench.

### regions
| Column | Meaning |
|---|---|
| `region_id` (PK) | Census region code (1 Northeast, 2 Midwest, 3 South, 4 West) |
| `region_name` (unique) | Census region name |

### divisions
| Column | Meaning |
|---|---|
| `division_id` (PK) | Census division code (1 to 9) |
| `division_name` (unique) | Census division name (e.g. Pacific, New England) |
| `region_id` (FK regions) | Region this division belongs to |

### states
| Column | Meaning |
|---|---|
| `state_abbreviation` (PK) | Two-letter postal code used by the CFPB (e.g. CA, PR, AE) |
| `fips_code` (unique, nullable) | Census FIPS state code (e.g. 06). NULL for military codes |
| `state_name` (unique) | Full name of the state, territory or military area |
| `jurisdiction_type` | State, District, Territory, Military or Freely Associated State (CHECK rule) |
| `division_id` (FK divisions, nullable) | Census division. NULL outside the 50 states and DC |

### state_demographics (Census ACS 2020-2024 5-year)
| Column | Meaning |
|---|---|
| `state_abbreviation` (PK, FK states) | State |
| `data_period` (PK) | Years covered by the estimates, read from `stg_acs.data_period` (set in `config.py`) |
| `total_population` | Total number of residents (>= 0) |
| `median_household_income_usd` | Median household income in US dollars (>= 0) |
| `poverty_rate_pct` | Percent of residents below the federal poverty line (0 to 100) |
| `bachelors_degree_or_higher_pct` | Percent of adults 25+ with a bachelor's degree or higher (0 to 100) |
| `unemployment_rate_pct` | Percent of the labor force (16+) that is unemployed (0 to 100) |

### product_categories
| Column | Meaning |
|---|---|
| `category_id` (PK) | Unique category ID |
| `category_name` (unique) | Stable product group (e.g. Credit reporting) |

### products
| Column | Meaning |
|---|---|
| `product_id` (PK) | Unique product ID |
| `product_name` (unique) | Product name exactly as the CFPB reports it |
| `category_id` (FK product_categories) | Category this product belongs to |

### sub_products
| Column | Meaning |
|---|---|
| `sub_product_id` (PK) | Unique sub-product ID |
| `product_id` (FK products) | Product this sub-product belongs to |
| `sub_product_name` | More specific product type, `Not specified` if blank. Unique together with `product_id` |

### issues
| Column | Meaning |
|---|---|
| `issue_id` (PK) | Unique issue ID |
| `issue_name` | Main issue, `Not specified` if blank |
| `sub_issue_name` | More specific issue, `Not specified` if blank. Unique together with `issue_name` |

### companies, submission_channels, company_responses, public_responses, tags
Each has an ID primary key and one unique name column:
`companies.company_name`, `submission_channels.channel_name`, `company_responses.response_name`, `public_responses.public_response_text`, `tags.tag_name`.

### complaints
| Column | Meaning |
|---|---|
| `complaint_id` (PK) | Unique CFPB complaint number |
| `date_received` | Date the CFPB received the complaint (CHECK: 2020-01-01 to 2024-12-31) |
| `date_sent_to_company` | Date the CFPB sent the complaint to the company |
| `sub_product_id` (FK sub_products) | Sub-product, and through it the product and category |
| `issue_id` (FK issues) | Issue and sub-issue |
| `company_id` (FK companies) | Company the complaint was filed against |
| `state_abbreviation` (FK states, nullable) | Consumer state, territory or military code. NULL if blank or unknown |
| `zip_code` | Consumer ZIP code, may have masked digits (e.g. 123XX) |
| `channel_id` (FK submission_channels, nullable) | How the complaint was submitted |
| `response_id` (FK company_responses, nullable) | Company response to the consumer |
| `public_response_id` (FK public_responses, nullable) | Public statement from the company |
| `response_was_timely` | 1 if on time, 0 if late, NULL if unknown |

The product is not stored in `complaints`: it is found through `sub_products.product_id`, which keeps the table in 3NF.

### complaint_tags
| Column | Meaning |
|---|---|
| `complaint_id` (PK, FK complaints) | Complaint that has the tag |
| `tag_id` (PK, FK tags) | Tag given to the complaint |

### complaint_response_audit
| Column | Meaning |
|---|---|
| `audit_id` (PK) | Unique audit row ID |
| `complaint_id` (FK complaints) | Complaint whose company response changed |
| `old_response_id` (FK company_responses, nullable) | Response before the change |
| `new_response_id` (FK company_responses, nullable) | Response after the change |
| `changed_at` | When the change was made (server time) |
| `changed_by` | MySQL account that made the change (user@host) |

## API code -> friendly name

### Census ACS (`state_demographics`)
| Census variable | Meaning | Column |
|---|---|---|
| `B01003_001E` | Total population | `total_population` |
| `B19013_001E` | Median household income (USD) | `median_household_income_usd` |
| `S1701_C03_001E` | Percent below poverty line | `poverty_rate_pct` |
| `B15003_022E` + `023E` + `024E` + `025E`, divided by `B15003_001E` | Adults 25+ with bachelor's, master's, professional or doctorate degree, as a share of all adults 25+ | `bachelors_degree_or_higher_pct` |
| `S2301_C04_001E` | Unemployment rate (percent) | `unemployment_rate_pct` |

The Census reports an unavailable estimate as a large negative number (for example -666666666). The cleaning stores these as NULL.

### CFPB API (`complaints` and lookups)
| CFPB API field | Stored in |
|---|---|
| `complaint_id` | `complaints.complaint_id` |
| `date_received` (timestamp) | `complaints.date_received` (date only) |
| `date_sent_to_company` (timestamp) | `complaints.date_sent_to_company` (date only) |
| `product` | `products.product_name` (grouped by `product_categories`) |
| `sub_product` | `sub_products.sub_product_name` |
| `issue`, `sub_issue` | `issues.issue_name`, `issues.sub_issue_name` |
| `company` | `companies.company_name` |
| `state` | `complaints.state_abbreviation` |
| `zip_code` | `complaints.zip_code` |
| `tags` | `tags.tag_name` through `complaint_tags` |
| `submitted_via` | `submission_channels.channel_name` |
| `company_public_response` | `public_responses.public_response_text` |
| `company_response` | `company_responses.response_name` |
| `timely` ("Yes"/"No") | `complaints.response_was_timely` (1/0) |
