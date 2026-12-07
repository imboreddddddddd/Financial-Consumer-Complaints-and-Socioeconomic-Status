# Financial Consumer Complaints and Socioeconomic Status

**CS3200 Database Design, Final Project Report (Research Path)**

**Group:** TODO (group number)

**Team:** Rachel Thomas, Shengjun (Mason) Sun, Kevin [LAST NAME]

> TODO (Mason): fill in Kevin's last name and the group number, then list the authors alphabetically by last name in the final version.

**Date:** December 2026

---

## Abstract

We built a MySQL 8 database that joins every consumer complaint the Consumer Financial Protection Bureau (CFPB) received from January 1, 2020 to December 31, 2024 (5,766,690 complaints) with Census American Community Survey (ACS) 2020-2024 5-year estimates for the 50 states, the District of Columbia and Puerto Rico. The schema has 16 tables in third normal form, four analysis views, a function, four stored procedures, three triggers and a scheduled event. A raw-data backtest (60 of 60 checks) and a database backtest (118 of 118 checks) show that no complaint was lost between download and final tables. Fifteen SQL queries test whether complaint rates and complaint types relate to income, poverty, education and unemployment. Income and education show almost no link with the overall complaint rate (Pearson r = 0.10 and 0.17), while unemployment shows a moderate one (r = 0.36). Once credit reporting is removed, richer and more-educated states file more complaints per resident. Complaints measure who files, not who is harmed.

---

## 1 Introduction

### 1.1 Motivation

The CFPB runs a public complaint system in which consumers report problems with credit reports, debt collectors, bank accounts, mortgages, credit cards and other financial products. The CFPB forwards each complaint to the company, records how the company responded, and publishes the record in the Consumer Complaint Database [1], [2]. More than a million complaints arrived in each of 2023 and 2024 (`docs/backtest_raw.txt`), which makes the database one of the largest public records of everyday financial problems in the United States.

The complaint database says little about the people who file. It records a state and a ZIP code that is sometimes masked, but no income, education or employment. The Census ACS [3] supplies those measures for each state. Joining the two sources lets us ask whether places with different economic conditions file different amounts or kinds of complaints, and whether companies respond to them differently.

### 1.2 Research questions

The project follows the research path. Our proposal listed five questions:

1. Do lower-income states file more or fewer complaints per 1,000 residents?
2. Does the mix of complaint types change with income, poverty, unemployment and education? For example, are debt collection and credit reporting a larger share in higher-poverty states?
3. Do complaint rates follow education, which could stand in for awareness of the CFPB?
4. Are there states where one type of complaint shows up much more often than elsewhere?
5. Do companies respond differently (monetary relief versus an explanation only) depending on state income?

### 1.3 Significance and use cases

If complaint rates track economic hardship, complaints could serve as an early signal of where consumers are struggling. If they track education instead, low complaint counts in some places may reflect low awareness of the CFPB rather than few problems, and outreach could be aimed there. A gap in how companies respond across income levels would also matter to regulators.

The database supports several kinds of users:

- **Analysts and students** can rank states, compare quartiles of states and track product categories over time with the views and the 15 documented queries.
- **A consumer-protection analyst** can call `sp_state_profile('MA')` to get one state's demographics, complaint rate, rank, product mix, response mix and top companies in one step.
- **A data steward** can correct a company response with `sp_reassign_company_response`, which runs inside a transaction and leaves an audit trail.

### 1.4 Key caveat

Complaints show who files, not who is harmed. A higher complaint rate can mean more financial problems, more awareness of the CFPB, easier internet access, or more activity by credit repair companies that file on people's behalf. The data cannot separate these causes, and every result below should be read with this in mind.

---

## 2 Database Design

### 2.1 Overview and ER diagram

The final schema has 16 tables plus 2 staging tables. Figure 1 shows the entity-relationship diagram.

![Figure 1. Entity-relationship diagram of the final schema](model.png)

*Figure 1. Entity-relationship diagram (16 final tables; staging tables omitted).*

> TODO (Mason): Mason is exporting the diagram from MySQL Workbench (reverse engineer, then export as PNG). Save it as `docs/model.png` so the image above displays, and as `model.pdf` for the submission.

The 16 tables fall into five groups (row counts are from the full load, `docs/backtest_db.txt`):

| Group | Table | One row per | Rows |
|---|---|---|---|
| Geography | `regions` | Census region | 4 |
| Geography | `divisions` | Census division | 9 |
| Geography | `states` | place code a complaint can carry (50 states, DC, 6 territories, 3 freely associated states, 3 military codes) | 63 |
| Geography | `state_demographics` | state and Census data period | 52 |
| Product | `product_categories` | stable product group | 10 |
| Product | `products` | CFPB product name | 14 |
| Product | `sub_products` | product and sub-product pair | 79 |
| Lookup | `issues` | issue and sub-issue pair | 306 |
| Lookup | `companies` | company | 5,880 |
| Lookup | `submission_channels` | submission channel | 6 |
| Lookup | `company_responses` | company response type | 5 |
| Lookup | `public_responses` | standard public statement | 10 |
| Lookup | `tags` | single tag value | 2 |
| Fact | `complaints` | complaint | 5,766,690 |
| Junction | `complaint_tags` | complaint and tag pair | 383,397 |
| Audit | `complaint_response_audit` | change to a complaint's company response | 0 until a response changes |


Two staging tables, `stg_complaints` and `stg_acs`, hold the raw API text before cleaning. They have no primary key on purpose, so duplicates can be counted before they are removed.

### 2.2 Key relationships and cardinality

- `regions` 1 to many `divisions`, and `divisions` 1 to many `states`. `states.division_id` is nullable because territories and military codes have no Census division.
- `states` 1 to 0..many `state_demographics`. Only the 50 states, DC and Puerto Rico have Census rows. The composite key (`state_abbreviation`, `data_period`) leaves room for more ACS periods later.
- `states` 1 to 0..many `complaints`. `complaints.state_abbreviation` is a nullable foreign key, because 24,873 complaints have no state.
- `product_categories` 1 to many `products`, `products` 1 to many `sub_products`, and `sub_products` 1 to many `complaints`. A complaint points to its sub-product, and the product and category are reached through it.
- `issues` and `companies` 1 to many `complaints` (required). `submission_channels`, `company_responses` and `public_responses` 1 to 0..many `complaints` (optional, nullable foreign keys).
- `complaints` many to many `tags`, resolved by the junction table `complaint_tags` with the composite primary key (`complaint_id`, `tag_id`).
- `complaints` 1 to 0..many `complaint_response_audit`. Each audit row also references `company_responses` twice, for the old and the new response.

### 2.3 Fixing the original schema

The first version of the schema, built with the original data pipeline, had eight problems. The redesign fixes each one:

| # | Problem in the original schema | Fix in the final schema |
|---|---|---|
| 1 | `states` stored both region and division, and region depends on division (a transitive dependency, so not 3NF). | Separate `regions` and `divisions` tables. A state stores only its division. |
| 2 | `complaints.tags` held lists such as "Older American, Servicemember" (not 1NF). | A `tags` table and a `complaint_tags` junction table with one row per complaint and tag. |
| 3 | The CFPB renamed several products during 2020-2024, which breaks year-over-year trends. | A `product_categories` table groups old and new names (Section 3.3). |
| 4 | Issue, sub-issue, submission channel and company response repeated as text in 5.7 million rows. | Lookup tables `issues`, `submission_channels`, `company_responses` and `public_responses` (plus `companies` and `sub_products`), referenced by integer keys. |
| 5 | No foreign key from complaints to states. | `complaints.state_abbreviation` is a foreign key to `states`. |
| 6 | The state filter kept any two-letter value, so territory and military codes slipped in unlabeled. | Every code is a row in `states` with a `jurisdiction_type` (State, District, Territory, Military, Freely Associated State). Territories are kept but left out of per-resident results. |
| 7 | Inner joins in the complaint insert could silently drop rows. | All lookup joins are LEFT JOINs, required blanks become "Not specified", and the load ends with a reconciliation that must show `missing_complaints = 0`. |
| 8 | The Census data period label was typed in both the SQL and `config.py`. | The label is set once in `config.py` and travels through `stg_acs.data_period` into `state_demographics`. |

One related item remains: the complaint date range (2020-01-01 to 2024-12-31) still appears in `config.py`, in the date filters of `insert_complaints.sql` and in the CHECK rule `chk_complaints_date`. `sql/README.md` documents that all three must change together.

### 2.4 Normalization (3NF)

- **First normal form.** Every column holds one value. The only multi-valued field in the source, `tags`, is split into `complaint_tags`.
- **Second normal form.** Most tables have a single-column key, so partial dependencies cannot occur. The composite-key tables are `state_demographics`, where every measure depends on both the state and the data period, and `complaint_tags`, which has no non-key columns. `sub_products` and `issues` use surrogate keys with a UNIQUE constraint on the natural pair.
- **Third normal form.** No non-key column depends on another non-key column. Region is reached through division, product through sub-product, and category through product, so none of them is stored in `states` or `complaints`. Every non-key column of `complaints` (dates, ZIP code, timely flag and foreign keys) describes the complaint itself. The ZIP code is kept next to the state because it is reported by the consumer and sometimes masked (for example 123XX), so it does not reliably determine the state.
- **No stored derived values.** Complaint counts and rates are computed in views, not stored, so they cannot fall out of date. The one derived Census value, the bachelor's-degree share, is computed once during cleaning from ACS counts that are not kept in the final tables.

### 2.5 Constraints and indexes

- **Primary keys** on every final table. **Foreign keys** for every relationship in Section 2.2, NOT NULL where a value is required (sub-product, issue, company) and nullable where it is optional (state, channel, responses).
- **UNIQUE** constraints on every lookup name, on FIPS codes and state names, and on the natural pairs in `sub_products` and `issues`.
- **CHECK** constraints: `jurisdiction_type` must be one of five values; population and income must be non-negative; poverty, bachelor's and unemployment percentages must be between 0 and 100; `date_received` must fall in the study period; `response_was_timely` must be 0 or 1.
- **Indexes** on `complaints` for date, state, sub-product, company, response and issue, the columns the queries filter and group on.
- All tables use InnoDB (needed for foreign keys and transactions) and `utf8mb4_unicode_ci`.

### 2.6 Views

Four views hide the joins and replace ID numbers with names:

| View | One row per | Used for |
|---|---|---|
| `v_state_complaint_rates` | state with Census data (52) | rates per 1,000 residents next to income, poverty, education and unemployment |
| `v_state_product_mix` | state and product | product and category counts, shares and rates |
| `v_state_company_responses` | state and company response | response mix, including territories |
| `v_complaints_detail` | complaint | one complaint with every name filled in |

### 2.7 Stored programs

`sql/create_stored_programs.sql` creates the objects below. Their behavior was tested on a separate test database (21 of 21 write tests passed) and on the main database in a read-only session (16 of 16 checks passed) (`.claude/reports/phase05-08_test.md`).

| Type | Name | What it does |
|---|---|---|
| Function | `fn_rate_per_1000(count, population)` | Complaints per 1,000 people, rounded to 3 decimals; returns NULL instead of an error when an input is NULL or the population is 0 or less. Used by most queries. |
| Procedure | `sp_state_profile(state)` | Four result sets for one place: demographics, rate and rank; product category mix next to the national mix; company response mix; top 5 companies. Rejects unknown codes with SQLSTATE 45000. |
| Procedure | `sp_compare_category_by_income(category)` | One product category's share and rate per 1,000 residents in each median-income quartile. |
| Procedure | `sp_reassign_company_response(id, response, timely)` | Changes one complaint's company response (and optionally the timely flag) inside a transaction. An EXIT HANDLER rolls back both changes and the audit row on any error. |
| Procedure | `sp_validate_demographics(...)` | Shared value checks (for example, median income between $10,000 and $500,000) called by the two demographics triggers. |
| Trigger | `trg_complaints_response_audit` | AFTER UPDATE on `complaints`: writes an audit row when `response_id` changes, including changes to or from NULL. |
| Trigger | `trg_demographics_before_insert` and `trg_demographics_before_update` | Reject impossible Census values with a message that names the state. |
| Event | `ev_purge_old_response_audit` | Runs daily and deletes audit rows older than two years. |

Transactions also protect the loads. `insert_complaints.sql` and `insert_state_demographics.sql` each run their inserts as one transaction, so a failed load never leaves a half-filled table.

For example, `CALL sp_state_profile('GA')` returns Georgia's rate of 39.297 complaints per 1,000 residents and rank 1 of 52, and a credit reporting share of 84.17% against 80.11% for the 52 places together. It also shows that Equifax, TransUnion and Experian received 27.30%, 26.21% and 24.77% of Georgia's complaints (`outputs/procedures_demo.md`).

---

## 3 Data Sources and Methods

### 3.1 Data sources

| Source | What we used | Access |
|---|---|---|
| CFPB Consumer Complaint Database [1], [2] | All complaints received 2020-01-01 to 2024-12-31: 5,766,690 rows, about 1.8 GB of CSV | CFPB public search API |
| Census ACS 2020-2024 5-year estimates [3] | Population (B01003) [5], median household income (B19013) [6], educational attainment (B15003) [7], poverty rate (S1701) [8] and unemployment rate (S2301) [9] for 52 places | Census Data API with an API key [4] |
| Census regions and divisions [10] | 4 regions and 9 divisions | Typed into `insert_states.sql` |

Our proposal also listed USDA Economic Research Service county data and Tableau. We used neither. Unemployment came from ACS table S2301, so the USDA data was not needed, and all charts were made in Python with matplotlib and plotly [12], [13]. We used the 5-year ACS because it covers all 52 places with one period that matches our 2020-2024 complaint window.

### 3.2 Acquisition

Kevin built the pipeline in `src/`, and it was extended during the redesign.

- **CFPB.** `src/cfpb_client.py` splits the study period into 60 calendar months. For each month it requests pages of up to 10,000 complaints from the CFPB API and follows the API's `search_after` cursor until a page comes back short. Failed requests are retried. Each month is saved as its own CSV file, and months that already have a file are skipped, so an interrupted download resumes where it stopped.
- **Census.** `src/census_client.py` requests the detailed-table variables and the subject-table variables (S1701, S2301) from the 2024 ACS 5-year endpoints, merges them one-to-one on the state code, and saves 52 rows.
- **Staging.** `src/load_cfpb.py` and `src/load_acs.py` load the CSV files into `stg_complaints` and `stg_acs` as plain text with pandas [11], so no value is changed on the way in.
- **Rebuild.** `src/load_db.py` runs the whole sequence: create the schema, load geography, load and clean the Census data, load and clean the complaints, then create the views and stored programs. The full rebuild from staged CSV files took about 11 minutes.

### 3.3 Cleaning rules

All cleaning runs in SQL (`sql/insert_complaints.sql`, `sql/insert_state_demographics.sql`):

- **Date range.** Only complaints received 2020-01-01 through 2024-12-31 are loaded, and timestamps such as `2020-01-01T00:10:33.000Z` become dates.
- **State mapping.** Codes found in `states` are kept. The text "UNITED STATES MINOR OUTLYING ISLANDS" (643 complaints) becomes `UM`. Anything else becomes NULL, and in practice that means only the 24,873 blanks. Territory, freely associated and military codes (VI, AE, AP, GU, AA, AS, MP, MH, FM: 3,230 complaints) are kept as labeled rows. No complaint is dropped because of its state.
- **Blanks.** A blank product, sub-product, issue, sub-issue or company becomes "Not specified" (98 sub-products and 6 issues), because those foreign keys are required. A blank channel or response becomes NULL.
- **Tags.** Lists are cut on commas and each item is trimmed, so "Older American, Servicemember" becomes two `complaint_tags` rows.
- **Product categories.** A CASE expression groups renamed labels. The two credit reporting names become "Credit reporting"; "Credit card or prepaid card", "Credit card" and "Prepaid card" become one card category; and the two payday loan names become "Payday, title, or personal loan". Every other product is its own category, which gives 10 categories from 14 product names.
- **Company names.** `company_name` uses a case-insensitive collation, so names that differ only in letter case or accents merge into one company. This reduced 5,887 raw names to 5,880. The stored spelling is the one used by the most complaints, so it is the same on every rebuild.
- **Census values.** Census missing-value codes (large negative numbers such as -666666666) become NULL. The bachelor's-degree share is the sum of the B15003 bachelor's, master's, professional and doctorate counts divided by all adults 25 and older.

### 3.4 Validation

We validated the data twice against a CFPB API reference snapshot for the same date range, taken on December 6, 2026.

- **Raw backtest** (`scripts/backtest_csv.py`, `docs/backtest_raw.txt`): **60 of 60 checks passed**, 0 flagged. Total rows (5,766,690), all 14 product counts, the top five states, every territory and military code, and all three tag combinations match the snapshot exactly. The blank-state count (24,873) is within 0.11% of the approximate reference (about 24,900). All 60 monthly files are present with no dates outside their month, and the ACS file has 52 rows with no blank, negative or non-numeric values.
- **Database backtest** (`scripts/backtest_db.py`, `docs/backtest_db.txt`): **118 of 118 checks passed**, 0 flagged. Raw rows, staging rows and final complaints are all 5,766,690, with no duplicate IDs and no staging ID missing from the final table. Every product, category, state, tag, year, channel and response count equals the raw backtest.

The populations reconcile with no losses:

| Step | Complaints |
|---|---|
| Raw CSV rows = staging rows = final `complaints` | 5,766,690 |
| minus no state | 24,873 |
| = complaints with a state (`v_state_company_responses`) | 5,741,817 |
| minus territory, freely associated and military codes | 3,230 |
| minus UM | 643 |
| = complaints in the 52 places with Census data (per-resident views) | 5,737,944 (99.50%) |

Finally, `scripts/verify_queries.py` rebuilt all 15 query results in pandas directly from the base tables, without the query SQL or the views, and matched every column exactly.

### 3.5 Tools

MySQL 8.4.13 in Docker [16], MySQL Workbench, Python 3.13 with pandas [11], SQLAlchemy and PyMySQL, matplotlib [12], plotly with kaleido [13], SciPy [14] for correlations, and Jupyter (`notebooks/analysis.ipynb`). Section 8 describes our use of AI tools.

### 3.6 Definitions used in the analysis

- **The 52 places** are the 50 states, DC and Puerto Rico, the only places with Census data. All per-resident rates and quartiles use only them.
- **Complaints per 1,000 residents** is the five-year complaint total divided by the 2020-2024 average population, times 1,000. Divide by 5 for a yearly rate. The 52 places together file 16.97 complaints per 1,000 residents over the five years (5,737,944 complaints over 338,156,808 residents, the sums in `outputs/q03.csv`).
- **Quartiles** sort the 52 places by one Census measure and cut them into four groups of 13 with `NTILE(4)`. Quartile 1 has the lowest values.
- **Pooled rate** for a group is its total complaints over its total population, so large states count more. **Average state rate** is the plain mean of the states' own rates. Georgia, Florida and Texas together file 33.2% of complaints in the 52 places, so they dominate the pooled rate of whichever quartile they fall in. We therefore quote the average state rate when asking whether a typical state's rate rises or falls.

---

## 4 Use Cases

This section presents 8 of our 15 queries. Each one shows the question, the SQL exactly as it appears in `queries/queries.sql` (without its header comment), a compact version of the result, and the chart where one exists. Section 4.9 summarizes the other seven. Full results are in `outputs/q01.csv` to `outputs/q15.csv`.

### 4.1 Use case 1 (Q1): Which states file the most complaints per resident?

**SQL (Q1):**

```sql
WITH demo AS (
    SELECT *
    FROM v_state_complaint_rates
    WHERE data_period = (SELECT MAX(data_period) FROM state_demographics)
)
SELECT
    -- Rank on the exact rate. The displayed rate is rounded to 3 decimals,
    -- and ranking on it could create false ties. CAST AS DOUBLE keeps full
    -- precision (plain / on whole numbers keeps only 4 decimals).
    RANK() OVER (ORDER BY CAST(complaint_count AS DOUBLE) / total_population DESC) AS rate_rank,
    state_abbreviation,
    state_name,
    region_name,
    total_population,
    complaint_count,
    fn_rate_per_1000(complaint_count, total_population) AS complaints_per_1000_residents,
    ROUND(fn_rate_per_1000(complaint_count, total_population)
          / fn_rate_per_1000(SUM(complaint_count) OVER (), SUM(total_population) OVER ()), 2)
        AS ratio_to_national_rate
FROM demo
ORDER BY rate_rank, state_abbreviation;
```

**Result (`outputs/q01.csv`, top 10 and bottom 3 of 52 rows):**

| Rank | State | Region | Population | Complaints | Per 1,000 residents | Ratio to national |
|---|---|---|---|---|---|---|
| 1 | GA | South | 10,940,407 | 429,930 | 39.297 | 2.32 |
| 2 | FL | South | 22,416,077 | 771,356 | 34.411 | 2.03 |
| 3 | DC | South | 681,294 | 21,884 | 32.121 | 1.89 |
| 4 | DE | South | 1,021,191 | 29,720 | 29.103 | 1.72 |
| 5 | NV | West | 3,184,612 | 85,809 | 26.945 | 1.59 |
| 6 | LA | South | 4,611,961 | 116,882 | 25.343 | 1.49 |
| 7 | MD | South | 6,206,011 | 149,025 | 24.013 | 1.42 |
| 8 | TX | South | 30,188,424 | 702,892 | 23.283 | 1.37 |
| 9 | AL | South | 5,086,768 | 117,802 | 23.159 | 1.36 |
| 10 | PA | Northeast | 13,018,639 | 286,536 | 22.010 | 1.30 |
| ... | ... | ... | ... | ... | ... | ... |
| 50 | MT | West | 1,116,875 | 3,465 | 3.102 | 0.18 |
| 51 | VT | Northeast | 647,106 | 1,989 | 3.074 | 0.18 |
| 52 | SD | Midwest | 907,428 | 2,473 | 2.725 | 0.16 |

![Figure 2. Complaints per 1,000 residents by state](../figures/fig01_map_rate.png)

*Figure 2. Complaints per 1,000 residents by state, 2020-2024 (data: `figures/data/fig01_map_rate.csv`).*

**Interpretation.** Georgia (39.3 per 1,000) and Florida (34.4) file at about twice the national rate, and South Dakota (2.7) files the least, a 14-fold spread. High-rate places cluster in the South and the mid-Atlantic, while the northern Plains and northern New England file the least. These are filing rates, so the map shows where people use the CFPB, not where financial harm is greatest.

### 4.2 Use case 2 (Q2): Does the ranking change without credit reporting?

Credit reporting is 79.91% of all complaints (`docs/backtest_db.txt`), so it can drive the ranking by itself.

**SQL (Q2):**

```sql
WITH demo AS (
    SELECT *
    FROM v_state_complaint_rates
    WHERE data_period = (SELECT MAX(data_period) FROM state_demographics)
),
-- Complaints outside credit reporting, counted per state.
non_credit AS (
    SELECT c.state_abbreviation, COUNT(*) AS complaint_count
    FROM complaints AS c
    JOIN sub_products       AS sp ON sp.sub_product_id = c.sub_product_id
    JOIN products           AS p  ON p.product_id = sp.product_id
    JOIN product_categories AS pc ON pc.category_id = p.category_id
    WHERE pc.category_name <> 'Credit reporting'
      AND c.state_abbreviation IS NOT NULL
    GROUP BY c.state_abbreviation
),
ranked AS (
    SELECT
        d.state_abbreviation,
        d.state_name,
        d.complaint_count AS all_complaints,
        COALESCE(n.complaint_count, 0) AS complaints_excl_credit_reporting,
        fn_rate_per_1000(d.complaint_count, d.total_population) AS rate_all_per_1000,
        fn_rate_per_1000(COALESCE(n.complaint_count, 0), d.total_population)
            AS rate_excl_credit_reporting_per_1000,
        -- Unrounded rates, used only for ranking (the rounded rates above
        -- are for display; ranking on them would create false ties).
        CAST(d.complaint_count AS DOUBLE) / d.total_population AS raw_rate_all,
        CAST(COALESCE(n.complaint_count, 0) AS DOUBLE) / d.total_population AS raw_rate_excl
    FROM demo AS d
    LEFT JOIN non_credit AS n ON n.state_abbreviation = d.state_abbreviation
)
SELECT
    RANK() OVER (ORDER BY raw_rate_excl DESC) AS rank_excl_credit_reporting,
    RANK() OVER (ORDER BY raw_rate_all DESC) AS rank_all_complaints,
    CAST(RANK() OVER (ORDER BY raw_rate_all DESC) AS SIGNED)
      - CAST(RANK() OVER (ORDER BY raw_rate_excl DESC) AS SIGNED) AS rank_change,
    state_abbreviation,
    state_name,
    all_complaints,
    complaints_excl_credit_reporting,
    ROUND(100 * complaints_excl_credit_reporting / NULLIF(all_complaints, 0), 2) AS pct_not_credit_reporting,
    rate_all_per_1000,
    rate_excl_credit_reporting_per_1000
FROM ranked
ORDER BY rank_excl_credit_reporting, state_abbreviation;
```

**Result (`outputs/q02.csv`, top 8 rows and the last row; CR = credit reporting):**

| Rank excl. CR | Rank all | Change | State | % not credit reporting | All per 1,000 | Excl. CR per 1,000 |
|---|---|---|---|---|---|---|
| 1 | 3 | 2 | DC | 25.69 | 32.121 | 8.252 |
| 2 | 1 | -1 | GA | 15.83 | 39.297 | 6.221 |
| 3 | 4 | 1 | DE | 19.95 | 29.103 | 5.806 |
| 4 | 2 | -2 | FL | 14.97 | 34.411 | 5.152 |
| 5 | 5 | 0 | NV | 18.70 | 26.945 | 5.040 |
| 6 | 7 | 1 | MD | 20.10 | 24.013 | 4.826 |
| 7 | 11 | 4 | NJ | 19.54 | 21.306 | 4.164 |
| 8 | 8 | 0 | TX | 17.25 | 23.283 | 4.017 |
| ... | ... | ... | ... | ... | ... | ... |
| 52 | 36 | -16 | PR | 11.28 | 5.718 | 0.645 |

![Figure 3. Complaints per 1,000 residents excluding credit reporting](../figures/fig02_map_rate_ex_credit.png)

*Figure 3. Complaints per 1,000 residents excluding the credit reporting category (data: `figures/data/fig02_map_rate_ex_credit.csv`).*

**Interpretation.** Without credit reporting, rates fall to between 0.645 (Puerto Rico) and 8.252 (DC) per 1,000, and DC moves from third to first. Georgia, Delaware, Florida and Nevada stay in the top five, so the South Atlantic pattern is not only a credit reporting effect. Puerto Rico falls 16 places to last because only 11.28% of its complaints are about something other than credit reporting.

### 4.3 Use case 3 (Q3): Do higher-income states file more or fewer complaints per resident?

**SQL (Q3):**

```sql
WITH demo AS (
    SELECT *
    FROM v_state_complaint_rates
    WHERE data_period = (SELECT MAX(data_period) FROM state_demographics)
),
quartiles AS (
    SELECT demo.*,
           NTILE(4) OVER (ORDER BY median_household_income_usd, state_abbreviation) AS income_quartile
    FROM demo
    WHERE median_household_income_usd IS NOT NULL
)
SELECT
    income_quartile,
    COUNT(*) AS states_in_quartile,
    MIN(median_household_income_usd) AS min_median_income_usd,
    MAX(median_household_income_usd) AS max_median_income_usd,
    SUM(total_population) AS total_population,
    SUM(complaint_count) AS complaint_count,
    fn_rate_per_1000(SUM(complaint_count), SUM(total_population)) AS pooled_complaints_per_1000,
    ROUND(AVG(complaints_per_1000_residents), 3) AS avg_state_complaints_per_1000,
    GROUP_CONCAT(state_abbreviation ORDER BY state_abbreviation SEPARATOR ' ') AS states
FROM quartiles
GROUP BY income_quartile
ORDER BY income_quartile;
```

**Result (`outputs/q03.csv`):**

| Income quartile | Min income (USD) | Max income (USD) | Complaints | Pooled per 1,000 | Average state per 1,000 | States |
|---|---|---|---|---|---|---|
| 1 | 26,297 | 71,389 | 826,298 | 13.380 | 12.681 | AL AR KY LA MO MS NM OH OK PR SC TN WV |
| 2 | 71,957 | 77,353 | 1,649,713 | 22.314 | 11.348 | FL GA IA IN KS ME MI MT NC ND NE SD WY |
| 3 | 77,485 | 89,062 | 1,931,573 | 18.064 | 14.357 | AZ DE ID IL MN NV NY OR PA RI TX VT WI |
| 4 | 92,788 | 109,870 | 1,330,360 | 13.925 | 12.605 | AK CA CO CT DC HI MA MD NH NJ UT VA WA |

![Figure 4. Complaint rate versus median household income](../figures/fig03_scatter_income.png)

*Figure 4. Complaint rate versus state median household income, with a least-squares line (data: `figures/data/fig03_scatter_income.csv`, `figures/data/scatter_correlations.csv`).*

**Interpretation.** The average state rate is flat across income quartiles (12.681, 11.348, 14.357, 12.605), and the correlation across the 52 places is r = 0.10 (p = 0.48). The pooled rate bulges in quartiles 2 and 3 only because Florida and Georgia (quartile 2) and Texas (quartile 3) sit there. Georgia and Florida are the only places more than two standard deviations from the trend line, and both have middle incomes.

### 4.4 Use case 4 (Q5): Do states with more poverty or more unemployment file more?

**SQL (Q5):**

```sql
WITH demo AS (
    SELECT *
    FROM v_state_complaint_rates
    WHERE data_period = (SELECT MAX(data_period) FROM state_demographics)
),
poverty AS (
    SELECT 'Poverty rate' AS quartile_type,
           poverty_rate_pct AS measure_pct,
           NTILE(4) OVER (ORDER BY poverty_rate_pct, state_abbreviation) AS quartile,
           total_population, complaint_count, complaints_per_1000_residents
    FROM demo
    WHERE poverty_rate_pct IS NOT NULL
),
unemployment AS (
    SELECT 'Unemployment rate' AS quartile_type,
           unemployment_rate_pct AS measure_pct,
           NTILE(4) OVER (ORDER BY unemployment_rate_pct, state_abbreviation) AS quartile,
           total_population, complaint_count, complaints_per_1000_residents
    FROM demo
    WHERE unemployment_rate_pct IS NOT NULL
),
both_groupings AS (
    SELECT * FROM poverty
    UNION ALL
    SELECT * FROM unemployment
)
SELECT
    quartile_type,
    quartile,
    COUNT(*) AS states_in_quartile,
    MIN(measure_pct) AS min_measure_pct,
    MAX(measure_pct) AS max_measure_pct,
    SUM(total_population) AS total_population,
    SUM(complaint_count) AS complaint_count,
    fn_rate_per_1000(SUM(complaint_count), SUM(total_population)) AS pooled_complaints_per_1000,
    ROUND(AVG(complaints_per_1000_residents), 3) AS avg_state_complaints_per_1000
FROM both_groupings
GROUP BY quartile_type, quartile
ORDER BY quartile_type, quartile;
```

**Result (`outputs/q05.csv`):**

| Grouping | Quartile | Min % | Max % | Complaints | Pooled per 1,000 | Average state per 1,000 |
|---|---|---|---|---|---|---|
| Poverty rate | 1 | 7.20 | 10.10 | 752,395 | 12.144 | 9.670 |
| Poverty rate | 2 | 10.40 | 11.80 | 677,411 | 14.203 | 9.339 |
| Poverty rate | 3 | 11.90 | 13.80 | 2,682,239 | 19.010 | 16.361 |
| Poverty rate | 4 | 13.80 | 40.50 | 1,625,899 | 18.601 | 15.623 |
| Unemployment rate | 1 | 2.80 | 3.90 | 129,139 | 4.929 | 4.316 |
| Unemployment rate | 2 | 4.00 | 4.90 | 1,713,316 | 17.221 | 13.250 |
| Unemployment rate | 3 | 4.90 | 5.60 | 2,021,882 | 19.707 | 16.583 |
| Unemployment rate | 4 | 5.70 | 10.70 | 1,873,607 | 17.053 | 16.843 |

**Interpretation.** Unemployment shows the clearest pattern of any Census measure. The 13 places with the lowest unemployment (2.8% to 3.9%) file 4.929 complaints per 1,000, while the other three quartiles file 17.053 to 19.707. Poverty shows a weaker step: the average state rate is 9.670 and 9.339 in the two lower-poverty quartiles and 16.361 and 15.623 in the two higher ones. Neither pattern shows that unemployment or poverty causes filing, since both measures are averages over whole states.

### 4.5 Use case 5 (Q6): Do lower- and higher-income states complain about different products?

**SQL (Q6):**

```sql
WITH demo AS (
    SELECT *
    FROM v_state_complaint_rates
    WHERE data_period = (SELECT MAX(data_period) FROM state_demographics)
),
quartiles AS (
    SELECT state_abbreviation, data_period,
           NTILE(4) OVER (ORDER BY median_household_income_usd, state_abbreviation) AS income_quartile
    FROM demo
    WHERE median_household_income_usd IS NOT NULL
),
mix AS (
    -- v_state_product_mix already counts complaints per state and product.
    SELECT q.income_quartile, m.category_name, SUM(m.complaint_count) AS complaint_count
    FROM v_state_product_mix AS m
    JOIN quartiles AS q
      ON q.state_abbreviation = m.state_abbreviation AND q.data_period = m.data_period
    GROUP BY q.income_quartile, m.category_name
)
SELECT
    income_quartile,
    category_name,
    complaint_count,
    ROUND(100 * complaint_count / SUM(complaint_count) OVER (PARTITION BY income_quartile), 2)
        AS pct_of_quartile_complaints,
    RANK() OVER (PARTITION BY income_quartile ORDER BY complaint_count DESC) AS category_rank_in_quartile
FROM mix
ORDER BY income_quartile, complaint_count DESC;
```

**Result (`outputs/q06.csv`, pivoted to one row per category; values are percent of the quartile's complaints):**

| Category | Q1 (lowest income) | Q2 | Q3 | Q4 (highest income) |
|---|---|---|---|---|
| Credit reporting | 80.95 | 83.04 | 80.56 | 75.28 |
| Debt collection | 7.72 | 6.86 | 7.07 | 6.93 |
| Credit card or prepaid card | 3.51 | 3.20 | 4.42 | 5.81 |
| Checking or savings account | 2.72 | 2.56 | 3.25 | 4.72 |
| Mortgage | 1.76 | 1.71 | 1.73 | 3.09 |
| Vehicle loan or lease | 0.96 | 0.81 | 0.76 | 0.98 |
| Money transfer, virtual currency, or money service | 0.88 | 0.79 | 1.00 | 1.54 |
| Payday, title, or personal loan | 0.71 | 0.44 | 0.47 | 0.59 |
| Student loan | 0.71 | 0.53 | 0.69 | 1.00 |
| Debt or credit management | 0.06 | 0.05 | 0.04 | 0.05 |

![Figure 5. Product mix by income quartile](../figures/fig05_mix_income_quartile.png)

*Figure 5. Product category mix by median-income quartile. Panel B removes credit reporting (data: `figures/data/fig05_mix_income_quartile.csv`).*

**Interpretation.** Credit reporting dominates every quartile but is smallest in the highest-income quartile (75.28% against 80.56% to 83.04%). That quartile has larger shares of credit card (5.81% against 3.51% in quartile 1), checking or savings (4.72% against 2.72%) and mortgage complaints (3.09% against 1.76%). Among complaints other than credit reporting, debt collection is 40.54% in the lowest-income quartile and 28.05% in the highest (Figure 5, panel B). This fits the idea that people complain about the products they use.

### 4.6 Use case 6 (Q8): Where is one category far more common than nationally?

The location quotient (LQ) is a category's share of a state's complaints divided by its share in all 52 places. The `per_resident_ratio` column compares volume per resident instead of share.

**SQL (Q8):**

```sql
WITH state_category AS (
    SELECT m.state_abbreviation, m.state_name, m.category_name,
           d.total_population,
           SUM(m.complaint_count) AS complaint_count
    FROM v_state_product_mix AS m
    JOIN state_demographics AS d
      ON d.state_abbreviation = m.state_abbreviation AND d.data_period = m.data_period
    WHERE m.data_period = (SELECT MAX(data_period) FROM state_demographics)
    GROUP BY m.state_abbreviation, m.state_name, m.category_name, d.total_population
),
-- Population of the 52 places together (the base of the national rate).
national_population AS (
    SELECT SUM(total_population) AS national_population
    FROM state_demographics
    WHERE data_period = (SELECT MAX(data_period) FROM state_demographics)
),
-- Add the three totals each share needs. Keeping whole numbers here (and
-- dividing once at the end) avoids rounding error in small shares.
totals AS (
    SELECT
        state_category.*,
        SUM(complaint_count) OVER (PARTITION BY state_abbreviation) AS state_total,
        SUM(complaint_count) OVER (PARTITION BY category_name)      AS category_total,
        SUM(complaint_count) OVER ()                                AS national_total
    FROM state_category
),
shares AS (
    SELECT
        totals.*,
        np.national_population,
        -- (count / state_total) / (category_total / national_total), rearranged
        (complaint_count * national_total) / (state_total * category_total) AS location_quotient,
        -- (count / state population) / (category_total / national population).
        -- CAST AS DOUBLE keeps full precision for the large products.
        (CAST(complaint_count AS DOUBLE) * np.national_population)
            / (CAST(total_population AS DOUBLE) * category_total) AS per_resident_ratio
    FROM totals
    CROSS JOIN national_population AS np
)
SELECT
    state_abbreviation,
    state_name,
    category_name,
    complaint_count,
    ROUND(100 * complaint_count / state_total, 2) AS state_category_pct,
    ROUND(100 * category_total / national_total, 2) AS national_category_pct,
    ROUND(location_quotient, 2) AS location_quotient,
    fn_rate_per_1000(complaint_count, total_population) AS state_category_per_1000_residents,
    fn_rate_per_1000(category_total, national_population) AS national_category_per_1000_residents,
    ROUND(per_resident_ratio, 2) AS per_resident_ratio
FROM shares
WHERE location_quotient >= 1.5
  AND complaint_count >= 100
ORDER BY location_quotient DESC, complaint_count DESC
LIMIT 25;
```

**Result (`outputs/q08.csv`, top 10 of 25 rows):**

| State | Category | Complaints | State % | National % | LQ | Per-resident ratio |
|---|---|---|---|---|---|---|
| ME | Student loan | 196 | 4.06 | 0.72 | 5.64 | 1.16 |
| VT | Mortgage | 224 | 11.26 | 2.04 | 5.51 | 1.0 |
| NH | Student loan | 229 | 3.47 | 0.72 | 4.81 | 1.34 |
| OR | Student loan | 687 | 3.42 | 0.72 | 4.75 | 1.32 |
| WY | Money transfer, virtual currency, or money service | 104 | 4.61 | 1.05 | 4.40 | 1.01 |
| MT | Student loan | 104 | 3.00 | 0.72 | 4.17 | 0.76 |
| VT | Credit card or prepaid card | 349 | 17.55 | 4.26 | 4.12 | 0.75 |
| MT | Money transfer, virtual currency, or money service | 133 | 3.84 | 1.05 | 3.67 | 0.67 |
| OR | Money transfer, virtual currency, or money service | 735 | 3.66 | 1.05 | 3.50 | 0.97 |
| ME | Mortgage | 340 | 7.04 | 2.04 | 3.45 | 0.71 |

**Interpretation.** Small northern states have the highest shares of student loan, mortgage and money transfer complaints, with LQs up to 5.64 (Maine, student loans). But their per-resident ratios are close to 1 (1.16 for Maine student loans, 1.00 for Vermont mortgages), so these states do not file more of those complaints per person. Their shares are high because they file few credit reporting complaints. The largest per-resident ratio in the top 10 is New Hampshire student loans at 1.34.

### 4.7 Use case 7 (Q9): Do higher-income states get relief more often?

**SQL (Q9):**

```sql
WITH demo AS (
    SELECT *
    FROM v_state_complaint_rates
    WHERE data_period = (SELECT MAX(data_period) FROM state_demographics)
),
quartiles AS (
    SELECT state_abbreviation,
           NTILE(4) OVER (ORDER BY median_household_income_usd, state_abbreviation) AS income_quartile
    FROM demo
    WHERE median_household_income_usd IS NOT NULL
),
-- Count complaints per state, company response and "is it credit
-- reporting?" first (a few hundred rows), then group below.
state_responses AS (
    SELECT
        c.state_abbreviation,
        COALESCE(cr.response_name, 'Not recorded') AS response_name,
        (pc.category_name = 'Credit reporting') AS is_credit_reporting,
        COUNT(*) AS complaint_count
    FROM complaints AS c
    JOIN sub_products       AS sp ON sp.sub_product_id = c.sub_product_id
    JOIN products           AS p  ON p.product_id = sp.product_id
    JOIN product_categories AS pc ON pc.category_id = p.category_id
    LEFT JOIN company_responses AS cr ON cr.response_id = c.response_id
    WHERE c.state_abbreviation IS NOT NULL
    GROUP BY c.state_abbreviation, COALESCE(cr.response_name, 'Not recorded'),
             (pc.category_name = 'Credit reporting')
),
-- Every row once for "All complaints", and the non-credit-reporting rows
-- a second time for "Excluding credit reporting".
scoped AS (
    SELECT 'All complaints' AS scope, sr.* FROM state_responses AS sr
    UNION ALL
    SELECT 'Excluding credit reporting' AS scope, sr.* FROM state_responses AS sr
    WHERE sr.is_credit_reporting = 0
),
responses AS (
    SELECT
        s.scope,
        q.income_quartile,
        SUM(s.complaint_count) AS all_complaints,
        SUM(CASE WHEN s.response_name = 'Closed with monetary relief'
                 THEN s.complaint_count ELSE 0 END) AS monetary,
        SUM(CASE WHEN s.response_name = 'Closed with non-monetary relief'
                 THEN s.complaint_count ELSE 0 END) AS non_monetary,
        SUM(CASE WHEN s.response_name = 'Closed with explanation'
                 THEN s.complaint_count ELSE 0 END) AS explanation,
        SUM(CASE WHEN s.response_name = 'Untimely response'
                 THEN s.complaint_count ELSE 0 END) AS untimely
    FROM scoped AS s
    JOIN quartiles AS q ON q.state_abbreviation = s.state_abbreviation
    GROUP BY s.scope, q.income_quartile
)
SELECT
    scope,
    income_quartile,
    all_complaints,
    ROUND(100 * monetary / all_complaints, 2) AS monetary_relief_pct,
    ROUND(100 * non_monetary / all_complaints, 2) AS non_monetary_relief_pct,
    ROUND(100 * (monetary + non_monetary) / all_complaints, 2) AS any_relief_pct,
    ROUND(100 * explanation / all_complaints, 2) AS explanation_pct,
    ROUND(100 * untimely / all_complaints, 2) AS untimely_pct,
    ROUND(100 * (all_complaints - monetary - non_monetary - explanation - untimely) / all_complaints, 2)
        AS other_or_not_recorded_pct,
    ROUND(100 * (monetary + non_monetary) / NULLIF(explanation, 0), 2) AS relief_per_100_explanations
FROM responses
ORDER BY scope, income_quartile;
```

**Result (`outputs/q09.csv`):**

| Scope | Income quartile | Complaints | Monetary % | Non-monetary % | Any relief % | Explanation % | Relief per 100 explanations |
|---|---|---|---|---|---|---|---|
| All complaints | 1 | 826,298 | 1.15 | 38.37 | 39.52 | 60.39 | 65.44 |
| All complaints | 2 | 1,649,713 | 1.09 | 40.75 | 41.84 | 58.08 | 72.04 |
| All complaints | 3 | 1,931,573 | 1.46 | 39.67 | 41.13 | 58.81 | 69.93 |
| All complaints | 4 | 1,330,360 | 2.34 | 36.49 | 38.83 | 61.08 | 63.57 |
| Excluding credit reporting | 1 | 157,428 | 5.78 | 12.09 | 17.87 | 81.79 | 21.85 |
| Excluding credit reporting | 2 | 279,784 | 6.16 | 12.66 | 18.82 | 80.88 | 23.27 |
| Excluding credit reporting | 3 | 375,422 | 7.24 | 14.27 | 21.50 | 78.25 | 27.48 |
| Excluding credit reporting | 4 | 328,822 | 9.16 | 10.88 | 20.04 | 79.70 | 25.15 |

![Figure 6. Company responses by income quartile](../figures/fig06_response_income_quartile.png)

*Figure 6. How companies closed complaints, by median-income quartile, all complaints (data: `figures/data/fig06_response_income_quartile.csv`).*

**Interpretation.** Any relief (monetary or non-monetary) is about the same in every quartile, 38.83% to 41.84%. Monetary relief is rare but twice as common in the highest-income quartile (2.34%) as in the lowest (1.15%). Part of that gap comes from product mix, since credit reporting complaints rarely end in money and quartile 4 has the fewest of them. However, the gap remains without credit reporting: monetary relief rises from 5.78% to 9.16% across the quartiles.

### 4.8 Use case 8 (Q11): How did each product category change from 2020 to 2024?

**SQL (Q11):**

```sql
WITH yearly AS (
    SELECT pc.category_id, YEAR(c.date_received) AS complaint_year, COUNT(*) AS complaint_count
    FROM complaints AS c
    JOIN sub_products       AS sp ON sp.sub_product_id = c.sub_product_id
    JOIN products           AS p  ON p.product_id = sp.product_id
    JOIN product_categories AS pc ON pc.category_id = p.category_id
    GROUP BY pc.category_id, YEAR(c.date_received)
),
years AS (
    SELECT DISTINCT complaint_year FROM yearly
),
-- Every category paired with every year, so missing years become 0.
filled AS (
    SELECT pc.category_name, y.complaint_year, COALESCE(yr.complaint_count, 0) AS complaint_count
    FROM product_categories AS pc
    CROSS JOIN years AS y
    LEFT JOIN yearly AS yr
           ON yr.category_id = pc.category_id AND yr.complaint_year = y.complaint_year
),
with_previous AS (
    SELECT
        filled.*,
        LAG(complaint_count) OVER (PARTITION BY category_name ORDER BY complaint_year) AS previous_year_count
    FROM filled
)
SELECT
    category_name,
    complaint_year,
    complaint_count,
    ROUND(100 * complaint_count / SUM(complaint_count) OVER (PARTITION BY complaint_year), 2)
        AS pct_of_year_complaints,
    previous_year_count,
    ROUND(100 * (complaint_count - previous_year_count) / NULLIF(previous_year_count, 0), 2)
        AS yoy_pct_change
FROM with_previous
ORDER BY category_name, complaint_year;
```

**Result (`outputs/q11.csv`, pivoted to one row per category; complaint counts per year):**

| Category | 2020 | 2021 | 2022 | 2023 | 2024 |
|---|---|---|---|---|---|
| Credit reporting | 283,715 | 307,538 | 604,181 | 1,046,866 | 2,365,584 |
| Debt collection | 53,868 | 70,300 | 59,438 | 68,106 | 155,894 |
| Credit card or prepaid card | 33,879 | 31,822 | 39,879 | 59,444 | 82,312 |
| Checking or savings account | 24,238 | 29,556 | 37,582 | 49,873 | 52,821 |
| Mortgage | 24,652 | 26,527 | 23,278 | 22,853 | 21,438 |
| Money transfer, virtual currency, or money service | 8,306 | 13,896 | 13,534 | 13,749 | 16,751 |
| Student loan | 4,385 | 4,126 | 7,952 | 10,629 | 14,643 |
| Vehicle loan or lease | 6,970 | 7,823 | 8,639 | 12,794 | 13,360 |
| Payday, title, or personal loan | 4,199 | 4,352 | 5,762 | 7,243 | 9,036 |
| Debt or credit management | 0 | 0 | 0 | 484 | 2,413 |
| **All categories** | **444,212** | **495,940** | **800,245** | **1,292,041** | **2,734,252** |
| Credit reporting share (%) | 63.87 | 62.01 | 75.50 | 81.02 | 86.52 |

![Figure 7. Annual complaints by product category](../figures/fig07_annual_category.png)

*Figure 7. Complaints received per year by product category, all 5,766,690 complaints (data: `figures/data/fig07_annual_category.csv`).*

**Interpretation.** Total complaints grew about 6.2 times, from 444,212 in 2020 to 2,734,252 in 2024, and 2024 alone holds 47.4% of the five-year total (`docs/backtest_raw.txt`). Credit reporting grew 8.3 times and rose from 63.87% to 86.52% of each year's complaints, while all other categories together grew 2.3 times. Debt collection more than doubled in 2024 (128.90% growth), and mortgage complaints fell in each of the last three years. The data cannot say why credit reporting surged. One possible reason is credit repair companies or template letters filing for consumers.

### 4.9 Other queries

| Query | Question | Result (file) |
|---|---|---|
| Q4 | Do states with more college graduates file more per resident? | The average state rate by bachelor's-degree quartile is 12.575, 11.712, 12.889 and 13.815 per 1,000, a slight rise with no clear pattern (`q04.csv`). |
| Q7 | Are debt collection and credit reporting a bigger share in higher-poverty states? | Credit reporting rises from 74.02% (lowest-poverty quartile) to 82.04% (highest), while debt collection stays between 6.58% and 7.28% (`q07.csv`). |
| Q10 | Do companies respond on time equally often everywhere? | Yes: 99.28% to 99.60% in every Census division, 99.50% overall (`q10.csv`). |
| Q12 | Which company receives the most complaints in each state? | One of the three credit bureaus in all 52 places: Equifax in 30, TransUnion in 20, Experian in 2, with 12.47% (Vermont) to 34.52% (Puerto Rico) of local complaints (`q12.csv`). |
| Q13 | Where are servicemember and older-American complaints most common? | Servicemember tags are most common in Alaska, Wyoming and Hawaii (171 to 177 per 1,000 complaints); older-American tags in Vermont (108 per 1,000) and Maine (78) (`q13.csv`). |
| Q14 | Do more-educated states submit through different channels? | Barely. The web share falls from 96.96% to 95.82% from the least- to the most-educated quartile, and referrals rise from 0.95% to 1.70% (`q14.csv`). |
| Q15 | How fast did complaints grow in each state? | Yearly growth (CAGR, 2020-2024) ranges from 15.59% (Arkansas, whose 2020 count is inflated by a spike) to 79.27% (Indiana). Measured from 2021, Arkansas grows 78.38% per year (`q15.csv`). |

---

## 5 Findings by Research Question

Every number below comes from a file in `outputs/`, `figures/data/` or `notebooks/analysis.ipynb` (the correlation summary cell), named in parentheses. Correlations are Pearson r across the 52 places, with the value for the 51 places without Puerto Rico in brackets where it matters.

### 5.1 RQ1: Do lower-income states file more or fewer complaints?

**Result.** Neither. Income has almost no relationship with the overall complaint rate.

**Key numbers.** r = 0.10, p = 0.48 [without Puerto Rico, r = 0.06] (`figures/data/scatter_correlations.csv`). The average state rate by income quartile is 12.681, 11.348, 14.357 and 12.605 per 1,000 (`outputs/q03.csv`). Unemployment is the strongest single correlate, r = 0.36, p = 0.010 [r = 0.54] (`notebooks/analysis.ipynb`), and the lowest-unemployment quartile files 4.929 per 1,000 against 17.053 to 19.707 in the others (`outputs/q05.csv`). Poverty is weak with Puerto Rico included (r = 0.08) and moderate without it (r = 0.31, p = 0.027) (`notebooks/analysis.ipynb`).

**Caveat.** The pooled quartile rates (13.380, 22.314, 18.064, 13.925) suggest an inverted U, but that shape comes from Georgia, Florida and Texas. A state-level correlation says nothing about whether lower-income people within a state file more.

### 5.2 RQ2: Does the complaint mix change with income, poverty, unemployment and education?

**Result.** Yes, modestly. Credit reporting takes a larger share in lower-income and higher-poverty states, while cards, bank accounts and mortgages take a larger share in higher-income states. The proposal's guess about debt collection is not supported, because its share of all complaints does not rise with poverty.

**Key numbers.** Credit reporting is 74.02% of complaints in the lowest-poverty quartile and 82.04% in the highest, and debt collection stays between 6.58% and 7.28% (`outputs/q07.csv`). By income, credit reporting is 75.28% in the top quartile against 80.56% to 83.04% elsewhere (`outputs/q06.csv`). Debt collection per resident does not follow income either: 1.033, 1.530, 1.278 and 0.965 per 1,000 by income quartile (`outputs/procedures_demo.md`). Within complaints other than credit reporting, however, debt collection is 40.54% in the lowest-income quartile and 28.05% in the highest (`figures/data/fig05_mix_income_quartile.csv`). Without credit reporting, the complaint rate correlates with income (r = 0.39, p = 0.004) and unemployment (r = 0.29, p = 0.034) but not with poverty (r = -0.10, p = 0.47) (`notebooks/analysis.ipynb`; Figure 8).

**Caveat.** Shares move together: when credit reporting dominates a state's complaints, every other category's share must shrink. Shares describe the mix, not how many people have a problem.

![Figure 8. Complaint rate excluding credit reporting versus poverty](../figures/fig08_scatter_poverty_ex_credit.png)

*Figure 8. Complaint rate excluding credit reporting versus poverty rate (data: `figures/data/fig08_scatter_poverty_ex_credit.csv`).*

### 5.3 RQ3: Do complaint rates follow education?

**Result.** Not for complaints overall. For complaints other than credit reporting, yes: more-educated states file more per resident. This fits the awareness idea but does not prove it.

**Key numbers.** For all complaints, r = 0.17, p = 0.23 [r = 0.16] (`figures/data/scatter_correlations.csv`), and the average state rate by bachelor's quartile is 12.575, 11.712, 12.889 and 13.815 (`outputs/q04.csv`). Excluding credit reporting, r = 0.48, p = 0.0003 [r = 0.47] (`notebooks/analysis.ipynb`). The most-educated quartile uses referrals (1.70%) and phone (1.97%) slightly more than the least-educated one (0.95% and 1.61%) (`outputs/q14.csv`).

**Caveat.** Education and income are related to each other, so their effects cannot be separated with 52 data points. DC, with a 64.25% bachelor's share (`outputs/q04.csv`), pulls the line up on its own.

![Figure 9. Complaint rate versus bachelor's degree share](../figures/fig04_scatter_education.png)

*Figure 9. Complaint rate versus share of adults with a bachelor's degree or higher (data: `figures/data/fig04_scatter_education.csv`).*

### 5.4 RQ4: Are there states where one type of complaint shows up much more often?

**Result.** By share, yes. By volume per resident, rarely. The places with unusual mixes are small northern states with few credit reporting complaints. The clearest volume outliers are the overall filing leaders, Georgia and Florida, whose complaints are mostly about credit reporting.

**Key numbers.** Maine student loans have an LQ of 5.64 but a per-resident ratio of 1.16, and Vermont mortgages have an LQ of 5.51 and a ratio of 1.00 (`outputs/q08.csv`). Georgia's credit reporting share is 84.17% against 80.11% for the 52 places (`outputs/procedures_demo.md`). Servicemember-tagged complaints are 176.5, 174.5 and 171.2 per 1,000 complaints in Alaska, Wyoming and Hawaii, against 25.5 in New York (`outputs/q13.csv`).

**Caveat.** Q8 keeps only state and category pairs with at least 100 complaints, but small states still carry noise. Tag rates depend on consumers choosing to identify themselves.

### 5.5 RQ5: Do companies respond differently by state income?

**Result.** The overall chance of relief does not depend on state income, but monetary relief is more common in higher-income states, even after removing credit reporting.

**Key numbers.** Any relief is 39.52%, 41.84%, 41.13% and 38.83% by income quartile. Monetary relief is 1.15% in quartile 1 and 2.34% in quartile 4. Excluding credit reporting, monetary relief rises from 5.78% to 9.16% (`outputs/q09.csv`). Timely responses are 99.28% to 99.60% in every division (`outputs/q10.csv`).

**Caveat.** Even without credit reporting, higher-income states file more card and bank account complaints (`figures/data/fig05_mix_income_quartile.csv`), and those are easier to refund. The gap may reflect what people complain about rather than how companies treat them. We also see only complaints that were filed.

---

## 6 Conclusions and Limitations

### 6.1 Accomplishments

We designed a 16-table schema in third normal form that fixes all eight problems in the original design. We loaded 5,766,690 complaints with zero rows lost and validated the result with 178 automated checks (60 raw, 118 database), all passing. On top of the schema we wrote four views, 15 documented queries, a function, four procedures, three triggers and an event, and tested each one. Eight figures and a notebook present the results.

### 6.2 Main findings

State income, poverty and education do not explain the overall complaint rate. Unemployment shows a moderate positive link. The clearest economic patterns appear in the mix of complaints and when credit reporting is set aside: richer, more-educated states file more complaints about cards, bank accounts and mortgages, and those complaints end in monetary relief more often.

### 6.3 Limitations

- **Filers, not victims.** Complaints measure who files. Awareness, internet access and credit repair services all affect filing, and the data cannot separate them from real harm.
- **2024 dominates.** 47.4% of all complaints arrived in 2024 (`docs/backtest_raw.txt`), so five-year results mostly describe 2024.
- **Credit reporting surge.** Credit reporting rose from 63.87% of complaints in 2020 to 86.52% in 2024 (`outputs/q11.csv`). Patterns in the total mostly reflect this one category, which is why we repeat key analyses without it.
- **Ecological inference.** Every comparison is between states. A state-level correlation cannot show that lower-income or less-educated individuals behave differently [15]. With 52 data points, a few states can move the results.
- **Mismatched time periods.** The ACS 5-year estimates average 2020-2024 into one value per state, while complaint counts changed sharply from year to year. Conditions in 2024 may differ from the five-year average.
- **Three states dominate pooled rates.** Georgia, Florida and Texas file 33.2% of complaints in the 52 places, so pooled quartile rates follow wherever they fall. We report average state rates alongside.
- **Puerto Rico.** Puerto Rico has Census data and is included in all per-resident results, but its 40.5% poverty rate and $26,297 median income are far from every state (`outputs/q05.csv`, `outputs/q03.csv`). Removing it changes the poverty correlation from r = 0.08 to r = 0.31, so we report key correlations both ways. It has no Census division and is left out of the division analysis (Q10).
- **Company-name merge.** Case-insensitive matching merged 5,887 raw company names into 5,880. This is intended, but a company that appears under truly different names (for example a parent and a subsidiary) is still counted separately.
- **CFPB revisions.** The CFPB can revise or remove historical records. Our data matched the December 6, 2026 snapshot exactly, but a later download may differ slightly.
- **Unused proposal sources.** We did not use the USDA ERS county data or Tableau listed in the proposal (Section 3.1).

### 6.4 Future work

- Analyze at the county or ZIP code level by linking complaint ZIP codes to ACS county or ZIP Code Tabulation Area data. Smaller areas would reduce the ecological problem, although masked ZIP codes limit how many complaints can be placed.
- Load ACS 1-year estimates for each year and store one `state_demographics` row per state and year (the key already allows several data periods), so complaints and conditions are matched year by year.
- Study companies directly: compare the three credit bureaus with other firms, and measure how much of the 2024 surge comes from a few companies or from credit repair filings.

---

## 7 Author Contributions

> TODO (Mason): confirm each person's contributions with the team and replace the placeholders.

- **Rachel Thomas:** TODO.
- **Shengjun (Mason) Sun:** TODO (for example: set the research questions, directed the database redesign and analysis, reviewed results, built the ER diagram, prepared the poster and final documents).
- **Kevin [LAST NAME]:** TODO. Kevin built the original data pipeline: the configuration, the CFPB and Census API clients, the staging loaders, the first cleaning SQL and views, and the rebuild script (`src/` and the first versions of `sql/`).

---

## 8 AI Use Statement

> TODO (Mason): confirm this wording before submission.

The professor permitted AI assistance for this project. We used AI tools (Claude Code) to write and test SQL and Python code, including the schema, cleaning scripts, queries, stored programs, backtests and figures, and to draft text for this report. The team chose the research questions, directed the work, reviewed the results and the text, and is responsible for the correctness of everything submitted.

---

## 9 References

All online sources were accessed on December 6, 2026.

[1] Consumer Financial Protection Bureau, "Consumer Complaint Database." [Online]. Available: https://www.consumerfinance.gov/data-research/consumer-complaints/

[2] Consumer Financial Protection Bureau, "Consumer Complaint Database API documentation." [Online]. Available: https://cfpb.github.io/api/ccdb/

[3] U.S. Census Bureau, "American Community Survey 5-Year Data," Census Data API. [Online]. Available: https://www.census.gov/data/developers/data-sets/acs-5year.html

[4] U.S. Census Bureau, "2024 ACS 5-Year Estimates: API variables (detailed tables and subject tables)." [Online]. Available: https://api.census.gov/data/2024/acs/acs5/variables.html and https://api.census.gov/data/2024/acs/acs5/subject/variables.html

[5] U.S. Census Bureau, "Table B01003: Total Population," American Community Survey 5-Year Estimates, 2020-2024. [Online]. Available: https://data.census.gov/table/ACSDT5Y2024.B01003

[6] U.S. Census Bureau, "Table B19013: Median Household Income in the Past 12 Months," American Community Survey 5-Year Estimates, 2020-2024. [Online]. Available: https://data.census.gov/table/ACSDT5Y2024.B19013

[7] U.S. Census Bureau, "Table B15003: Educational Attainment for the Population 25 Years and Over," American Community Survey 5-Year Estimates, 2020-2024. [Online]. Available: https://data.census.gov/table/ACSDT5Y2024.B15003

[8] U.S. Census Bureau, "Table S1701: Poverty Status in the Past 12 Months," American Community Survey 5-Year Estimates, 2020-2024. [Online]. Available: https://data.census.gov/table/ACSST5Y2024.S1701

[9] U.S. Census Bureau, "Table S2301: Employment Status," American Community Survey 5-Year Estimates, 2020-2024. [Online]. Available: https://data.census.gov/table/ACSST5Y2024.S2301

[10] U.S. Census Bureau, "Census Regions and Divisions of the United States." [Online]. Available: https://www2.census.gov/geo/pdfs/maps-data/maps/reference/us_regdiv.pdf

[11] W. McKinney, "Data structures for statistical computing in Python," in *Proc. 9th Python in Science Conf.*, 2010, pp. 56-61.

[12] J. D. Hunter, "Matplotlib: A 2D graphics environment," *Computing in Science & Engineering*, vol. 9, no. 3, pp. 90-95, 2007.

[13] Plotly Technologies Inc., "Plotly Python graphing library." [Online]. Available: https://plotly.com/python/

[14] P. Virtanen et al., "SciPy 1.0: Fundamental algorithms for scientific computing in Python," *Nature Methods*, vol. 17, pp. 261-272, 2020.

[15] W. S. Robinson, "Ecological correlations and the behavior of individuals," *American Sociological Review*, vol. 15, no. 3, pp. 351-357, 1950.

[16] Oracle Corporation, "MySQL 8.4 Reference Manual." [Online]. Available: https://dev.mysql.com/doc/refman/8.4/en/

> TODO (Mason): open each link once before submission to confirm it still works.
