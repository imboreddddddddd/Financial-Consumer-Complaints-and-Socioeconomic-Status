-- Clean the raw Census data and load it into state_demographics.
-- Run after src/load_acs.py has loaded stg_acs.
--
-- What changes along the way:
--   * The Census FIPS code (e.g. 06) is matched to states.fips_code to
--     find the two-letter abbreviation (e.g. CA).
--   * The data period label comes from stg_acs.data_period, which
--     load_acs.py copies from config.ACS_DATA_PERIOD_LABEL. That way the
--     label is typed in only one place.
--   * Negative Census values mean "missing or unavailable" (for example
--     -666666666). They become NULL.
--     The percentages are cast to a wide DECIMAL(15,2) first: a narrow
--     type cannot hold -888888888, and MySQL would stop with an
--     "out of range" error before the NULL check runs.
--   * The education percentage adds four degree counts and divides by
--     the number of adults age 25+.

-- No USE statement on purpose: src/load_db.py connects to the database
-- named by DB_NAME in .env. In MySQL Workbench, select the database first
-- (double-click it in the schema list), then run this file.

-- The DELETE and INSERT run as one transaction: if the INSERT fails (for
-- example a value breaks a CHECK rule or a trigger rejects it), nothing
-- is saved and the rows that were there before are kept.
START TRANSACTION;

DELETE FROM state_demographics;

INSERT INTO state_demographics (
    state_abbreviation,
    data_period,
    total_population,
    median_household_income_usd,
    poverty_rate_pct,
    bachelors_degree_or_higher_pct,
    unemployment_rate_pct
)
SELECT
    st.state_abbreviation,
    a.data_period,

    -- Population: convert to a number, or NULL if unavailable.
    CASE WHEN CAST(a.B01003_001E AS SIGNED) >= 0
         THEN CAST(a.B01003_001E AS SIGNED) END,

    -- Median household income: convert to a number, or NULL if unavailable.
    CASE WHEN CAST(a.B19013_001E AS SIGNED) >= 0
         THEN CAST(a.B19013_001E AS SIGNED) END,

    -- Poverty rate (already a percentage).
    CASE WHEN CAST(a.S1701_C03_001E AS DECIMAL(15,2)) >= 0
         THEN CAST(a.S1701_C03_001E AS DECIMAL(15,2)) END,

    -- Percentage of adults 25+ with a bachelor's degree or higher.
    -- Adds bachelor's, master's, professional and doctorate degrees.
    -- NULL if any of the counts is unavailable.
    CASE
        WHEN CAST(a.B15003_001E AS SIGNED) > 0
         AND CAST(a.B15003_022E AS SIGNED) >= 0
         AND CAST(a.B15003_023E AS SIGNED) >= 0
         AND CAST(a.B15003_024E AS SIGNED) >= 0
         AND CAST(a.B15003_025E AS SIGNED) >= 0
        THEN ROUND(
            100 * (
                CAST(a.B15003_022E AS SIGNED)
                + CAST(a.B15003_023E AS SIGNED)
                + CAST(a.B15003_024E AS SIGNED)
                + CAST(a.B15003_025E AS SIGNED)
            ) / CAST(a.B15003_001E AS SIGNED), 2
        )
    END,

    -- Unemployment rate (already a percentage).
    CASE WHEN CAST(a.S2301_C04_001E AS DECIMAL(15,2)) >= 0
         THEN CAST(a.S2301_C04_001E AS DECIMAL(15,2)) END
FROM stg_acs AS a
JOIN states AS st ON st.fips_code = a.state;

COMMIT;

-- Check the results. Expect 52 rows (50 states, DC, Puerto Rico),
-- 0 unmatched Census rows, and ideally no missing values.
SELECT
    (SELECT COUNT(*) FROM stg_acs)          AS staging_rows,
    (SELECT COUNT(*)
       FROM stg_acs AS a
       LEFT JOIN states AS st ON st.fips_code = a.state
      WHERE st.state_abbreviation IS NULL)  AS unmatched_staging_rows,
    COUNT(*)                                AS demographic_rows,
    SUM(total_population IS NULL)           AS missing_population,
    SUM(median_household_income_usd IS NULL) AS missing_income,
    SUM(poverty_rate_pct IS NULL)           AS missing_poverty,
    SUM(bachelors_degree_or_higher_pct IS NULL) AS missing_education,
    SUM(unemployment_rate_pct IS NULL)      AS missing_unemployment
FROM state_demographics;
