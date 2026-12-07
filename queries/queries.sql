-- ======================================================================
-- 15 research queries
-- Project: Financial Consumer Complaints and Socioeconomic Status
-- Data:    CFPB complaints received 2020-01-01 to 2024-12-31, joined to
--          Census ACS 2020-2024 5-year state estimates.
--
-- Before running: load the database with src/load_db.py. These queries
-- use the analysis views from sql/create_views.sql and the function
-- fn_rate_per_1000 from sql/create_stored_programs.sql.
--
-- Every query can be run on its own (after the USE line below).
--
-- Terms used below:
--   * "The 52 places": the 50 states, DC and Puerto Rico. These are the
--     only places with Census demographics, so every per-resident rate
--     and every quartile uses only them. Territories, military codes and
--     complaints with no state are left out of those queries.
--   * "Complaints per 1,000 residents": all complaints received in the
--     five years 2020-2024, divided by the 2020-2024 average population,
--     times 1,000. Divide by 5 for a yearly rate.
--   * Quartile: the 52 places are sorted by a Census measure and cut into
--     4 groups of 13 with NTILE(4). Quartile 1 has the LOWEST values of
--     that measure and quartile 4 the HIGHEST. Ties are broken by state
--     code so the result is the same every run.
--   * "Pooled rate" for a group = total complaints / total population
--     of the group (big states count more). "Average state rate" = plain
--     average of the states' own rates (every state counts the same).
--   * If state_demographics ever holds more than one data_period, these
--     queries use the newest one (MAX(data_period)).
--
-- Reminder: complaints show who FILES, not who is harmed. A higher rate
-- can mean more problems, more awareness of the CFPB, or both.
-- ======================================================================

-- This file is the standalone submission file, so it names the database
-- itself. If you loaded the data into a different database (DB_NAME in
-- .env), change the name on the next line before running the file.
USE consumer_complaints;


-- ----------------------------------------------------------------------
-- Q1. Which states file the most complaints per resident?
-- Complaints per 1,000 residents for each of the 52 places, ranked from
-- highest to lowest.
--
-- Output (52 rows, one per place):
--   rate_rank                      1 = highest complaint rate (ties share a rank).
--                                  Ranked on the unrounded rate, so two places
--                                  tie only if their rates are truly equal.
--   state_abbreviation, state_name the place
--   region_name                    Census region (NULL for Puerto Rico)
--   total_population               residents, 2020-2024 average (people)
--   complaint_count                complaints received 2020-2024 (count)
--   complaints_per_1000_residents  complaint_count per 1,000 residents (2020-2024 total)
--   ratio_to_national_rate         this rate / rate of all 52 places together
--                                  (1.50 = 50% above the national rate)
-- ----------------------------------------------------------------------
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


-- ----------------------------------------------------------------------
-- Q2. Does the state ranking change when credit reporting is removed?
-- Credit reporting is about 80% of all complaints, so it can drive the
-- Q1 ranking by itself. This query recomputes the rate without the
-- "Credit reporting" product category and compares ranks.
--
-- Output (52 rows, one per place, ordered by the new rank):
--   rank_excl_credit_reporting     rank by the rate below (1 = highest)
--   rank_all_complaints            rank from Q1 (all complaints)
--                                  Both ranks use the unrounded rates, so two
--                                  places tie only if their rates are truly equal.
--   rank_change                    rank_all_complaints - rank_excl_credit_reporting
--                                  (positive = the state moves UP the list
--                                  once credit reporting is removed)
--   state_abbreviation, state_name the place
--   all_complaints                 complaints 2020-2024, every category (count)
--   complaints_excl_credit_reporting  complaints 2020-2024 outside credit reporting (count)
--   pct_not_credit_reporting       share of the state's complaints outside credit reporting (%)
--   rate_all_per_1000              all complaints per 1,000 residents (2020-2024 total)
--   rate_excl_credit_reporting_per_1000  non-credit-reporting complaints per 1,000 residents
-- ----------------------------------------------------------------------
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


-- ----------------------------------------------------------------------
-- Q3. Do higher-income states file more or fewer complaints per resident?
-- The 52 places are split into 4 groups by median household income.
--
-- How to read the two rates: GA, FL and TX alone file about a third of
-- the complaints in the 52 places, so they dominate the pooled rate of
-- whichever group they fall in. The average state rate gives every
-- place the same weight and is the better number to quote when asking
-- whether a typical state's rate rises or falls with the measure.
--
-- Output (4 rows, one per quartile):
--   income_quartile                1 = lowest-income 13 places, 4 = highest-income 13
--   states_in_quartile             number of places in the group
--   min_median_income_usd          lowest state median household income in the group (USD)
--   max_median_income_usd          highest state median household income in the group (USD)
--   total_population               residents in the group (people)
--   complaint_count                complaints 2020-2024 from the group (count)
--   pooled_complaints_per_1000     complaint_count per 1,000 residents of the group
--   avg_state_complaints_per_1000  plain average of the states' own rates
--   states                         state codes in the group
-- ----------------------------------------------------------------------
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


-- ----------------------------------------------------------------------
-- Q4. Do states with more college graduates file more or fewer
-- complaints per resident?
-- Same as Q3, but the 52 places are grouped by the percent of adults
-- 25+ with a bachelor's degree or higher.
--
-- How to read the two rates: GA, FL and TX alone file about a third of
-- the complaints in the 52 places, so they dominate the pooled rate of
-- whichever group they fall in. The average state rate gives every
-- place the same weight and is the better number to quote when asking
-- whether a typical state's rate rises or falls with the measure.
--
-- Output (4 rows, one per quartile):
--   bachelors_quartile             1 = least-educated 13 places, 4 = most-educated 13
--   states_in_quartile             number of places in the group
--   min_bachelors_pct              lowest state bachelor's-or-higher share in the group (%)
--   max_bachelors_pct              highest state bachelor's-or-higher share in the group (%)
--   total_population               residents in the group (people)
--   complaint_count                complaints 2020-2024 from the group (count)
--   pooled_complaints_per_1000     complaint_count per 1,000 residents of the group
--   avg_state_complaints_per_1000  plain average of the states' own rates
--   states                         state codes in the group
-- ----------------------------------------------------------------------
WITH demo AS (
    SELECT *
    FROM v_state_complaint_rates
    WHERE data_period = (SELECT MAX(data_period) FROM state_demographics)
),
quartiles AS (
    SELECT demo.*,
           NTILE(4) OVER (ORDER BY bachelors_degree_or_higher_pct, state_abbreviation) AS bachelors_quartile
    FROM demo
    WHERE bachelors_degree_or_higher_pct IS NOT NULL
)
SELECT
    bachelors_quartile,
    COUNT(*) AS states_in_quartile,
    MIN(bachelors_degree_or_higher_pct) AS min_bachelors_pct,
    MAX(bachelors_degree_or_higher_pct) AS max_bachelors_pct,
    SUM(total_population) AS total_population,
    SUM(complaint_count) AS complaint_count,
    fn_rate_per_1000(SUM(complaint_count), SUM(total_population)) AS pooled_complaints_per_1000,
    ROUND(AVG(complaints_per_1000_residents), 3) AS avg_state_complaints_per_1000,
    GROUP_CONCAT(state_abbreviation ORDER BY state_abbreviation SEPARATOR ' ') AS states
FROM quartiles
GROUP BY bachelors_quartile
ORDER BY bachelors_quartile;


-- ----------------------------------------------------------------------
-- Q5. Do states with more poverty, or more unemployment, file more
-- complaints per resident?
-- Two groupings in one result: by poverty rate and by unemployment rate.
-- The quartile_type column says which grouping a row belongs to.
--
-- How to read the two rates: GA, FL and TX alone file about a third of
-- the complaints in the 52 places, so they dominate the pooled rate of
-- whichever group they fall in. The average state rate gives every
-- place the same weight and is the better number to quote when asking
-- whether a typical state's rate rises or falls with the measure.
--
-- Output (8 rows: 4 poverty quartiles, then 4 unemployment quartiles):
--   quartile_type                  'Poverty rate' or 'Unemployment rate'
--   quartile                       1 = lowest 13 places on that measure, 4 = highest 13
--   states_in_quartile             number of places in the group
--   min_measure_pct                lowest value of the measure in the group (%)
--   max_measure_pct                highest value of the measure in the group (%)
--   total_population               residents in the group (people)
--   complaint_count                complaints 2020-2024 from the group (count)
--   pooled_complaints_per_1000     complaint_count per 1,000 residents of the group
--   avg_state_complaints_per_1000  plain average of the states' own rates
-- ----------------------------------------------------------------------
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


-- ----------------------------------------------------------------------
-- Q6. Do lower-income and higher-income states complain about different
-- kinds of financial products?
-- Product category mix (share of complaints) in each median-income
-- quartile. Renamed CFPB products are already grouped by category.
--
-- Output (about 40 rows: one per income quartile and product category):
--   income_quartile                1 = lowest-income 13 places, 4 = highest-income 13
--   category_name                  product category
--   complaint_count                complaints 2020-2024 in this quartile and category (count)
--   pct_of_quartile_complaints     share of the quartile's complaints in this category (%)
--                                  (each quartile adds up to 100)
--   category_rank_in_quartile      1 = the quartile's most common category
-- ----------------------------------------------------------------------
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


-- ----------------------------------------------------------------------
-- Q7. Are debt collection and credit reporting complaints a bigger part
-- of the mix in higher-poverty states?
-- These two categories are about debts and credit records, which we
-- expect to matter more where more people are in financial hardship.
--
-- Output (4 rows, one per poverty quartile):
--   poverty_quartile               1 = lowest-poverty 13 places, 4 = highest-poverty 13
--   min_poverty_pct, max_poverty_pct  range of state poverty rates in the group (%)
--   all_complaints                 complaints 2020-2024 in the group (count)
--   debt_collection_complaints     Debt collection complaints (count)
--   credit_reporting_complaints    Credit reporting complaints (count)
--   debt_collection_pct            Debt collection share of all_complaints (%)
--   credit_reporting_pct           Credit reporting share of all_complaints (%)
--   combined_pct                   the two categories together (%)
--   combined_per_1000_residents    the two categories together per 1,000 residents (2020-2024 total)
-- ----------------------------------------------------------------------
WITH demo AS (
    SELECT *
    FROM v_state_complaint_rates
    WHERE data_period = (SELECT MAX(data_period) FROM state_demographics)
),
quartiles AS (
    SELECT state_abbreviation, data_period, total_population, poverty_rate_pct,
           NTILE(4) OVER (ORDER BY poverty_rate_pct, state_abbreviation) AS poverty_quartile
    FROM demo
    WHERE poverty_rate_pct IS NOT NULL
),
-- One row per state with the two category counts and the total.
state_counts AS (
    SELECT
        m.state_abbreviation,
        SUM(m.complaint_count) AS all_complaints,
        SUM(CASE WHEN m.category_name = 'Debt collection'  THEN m.complaint_count ELSE 0 END) AS debt_collection,
        SUM(CASE WHEN m.category_name = 'Credit reporting' THEN m.complaint_count ELSE 0 END) AS credit_reporting
    FROM v_state_product_mix AS m
    WHERE m.data_period = (SELECT MAX(data_period) FROM state_demographics)
    GROUP BY m.state_abbreviation
)
SELECT
    q.poverty_quartile,
    MIN(q.poverty_rate_pct) AS min_poverty_pct,
    MAX(q.poverty_rate_pct) AS max_poverty_pct,
    SUM(COALESCE(sc.all_complaints, 0)) AS all_complaints,
    SUM(COALESCE(sc.debt_collection, 0)) AS debt_collection_complaints,
    SUM(COALESCE(sc.credit_reporting, 0)) AS credit_reporting_complaints,
    ROUND(100 * SUM(sc.debt_collection)  / NULLIF(SUM(sc.all_complaints), 0), 2) AS debt_collection_pct,
    ROUND(100 * SUM(sc.credit_reporting) / NULLIF(SUM(sc.all_complaints), 0), 2) AS credit_reporting_pct,
    ROUND(100 * SUM(sc.debt_collection + sc.credit_reporting) / NULLIF(SUM(sc.all_complaints), 0), 2)
        AS combined_pct,
    fn_rate_per_1000(SUM(COALESCE(sc.debt_collection + sc.credit_reporting, 0)), SUM(q.total_population))
        AS combined_per_1000_residents
FROM quartiles AS q
LEFT JOIN state_counts AS sc ON sc.state_abbreviation = q.state_abbreviation
GROUP BY q.poverty_quartile
ORDER BY q.poverty_quartile;


-- ----------------------------------------------------------------------
-- Q8. Which product categories make up a much larger share of a state's
-- complaints than of the nation's complaints, and do those states also
-- file more of that category per resident?
-- Location quotient (LQ) = category's share of the state's complaints
-- divided by the category's share of all complaints in the 52 places.
-- LQ = 1 means "same share as the nation", LQ = 2 means "twice the
-- national share". We keep LQ >= 1.5 and at least 100 complaints (so tiny
-- counts do not show up by chance), and list the top 25.
--
-- Share is not volume. Credit reporting is about 80% of complaints in
-- the 52 places, so a state that files few credit reporting complaints
-- (for example Vermont) has a high share for every OTHER category even if
-- its residents file no more of them than residents elsewhere. The
-- per_resident_ratio column separates the two ideas: it compares the
-- state's complaints in the category per resident with the national
-- complaints in the category per resident.
--   * high LQ and per_resident_ratio near 1: the category is over-represented
--     only because the state files fewer complaints of other kinds
--   * high LQ and per_resident_ratio well above 1: residents really file
--     more complaints in this category than residents nationally
--
-- Output (up to 25 rows, highest LQ first):
--   state_abbreviation, state_name the place
--   category_name                  product category
--   complaint_count                complaints 2020-2024 in this state and category (count)
--   state_category_pct             category share of the state's complaints (%)
--   national_category_pct          category share of all complaints in the 52 places (%)
--   location_quotient              state_category_pct / national_category_pct (ratio)
--   state_category_per_1000_residents     this state's complaints in the category per
--                                         1,000 residents (2020-2024 total)
--   national_category_per_1000_residents  complaints in the category per 1,000 residents
--                                         of all 52 places together (2020-2024 total)
--   per_resident_ratio             state rate / national rate for the category
--                                  (1.00 = same per resident as the nation)
-- ----------------------------------------------------------------------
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


-- ----------------------------------------------------------------------
-- Q9. Do complaints from higher-income states end in relief (money back
-- or a fix) more often than complaints from lower-income states?
-- Company response mix in each median-income quartile, shown twice:
-- once for all complaints and once without credit reporting complaints.
--
-- Why two scopes: the response a company gives depends a lot on the
-- product. Credit reporting complaints (about 80% of the total) almost
-- never end in monetary relief, and the highest-income quartile has a
-- smaller credit reporting share than the other quartiles. So part of
-- any income gap in the "All complaints" rows can come from product mix
-- alone. The "Excluding credit reporting" rows remove most of that mix
-- effect; a gap that is still there is not just a mix effect.
--
-- Output (8 rows: 4 income quartiles for each scope):
--   scope                          'All complaints' or 'Excluding credit reporting'
--   income_quartile                1 = lowest-income 13 places, 4 = highest-income 13
--   all_complaints                 complaints 2020-2024 in the group and scope (count)
--   monetary_relief_pct            "Closed with monetary relief" (%)
--   non_monetary_relief_pct        "Closed with non-monetary relief" (%)
--   any_relief_pct                 the two relief types together (%)
--   explanation_pct                "Closed with explanation" (no relief) (%)
--   untimely_pct                   "Untimely response" (%)
--   other_or_not_recorded_pct      any other response, such as "In progress", or none (%)
--   relief_per_100_explanations    relief responses for every 100 "explanation" responses (ratio x 100)
-- All percentages are shares of all_complaints in the same row.
-- ----------------------------------------------------------------------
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


-- ----------------------------------------------------------------------
-- Q10. Do companies answer complaints on time equally often in every
-- part of the country?
-- Timely response rate by Census region and division. WITH ROLLUP adds a
-- subtotal row for each region and a grand total row.
-- Uses the 50 states and DC (the only places with a Census division), so
-- it does not need the demographics table.
--
-- Output (14 rows: 9 divisions, 4 region subtotals, 1 grand total):
--   region_name                    Census region, or 'All regions' on the grand total row
--   division_name                  Census division, or 'All divisions' on a subtotal row
--   complaint_count                complaints 2020-2024 (count)
--   complaints_with_timely_flag    complaints where the timely field was filled in (count)
--   timely_complaints              complaints the company answered on time (count)
--   timely_response_pct            timely_complaints / complaints_with_timely_flag (%)
-- ----------------------------------------------------------------------
WITH by_state AS (
    -- Count per state first, so the join below works on ~51 rows, not millions.
    SELECT
        state_abbreviation,
        COUNT(*) AS complaint_count,
        SUM(response_was_timely IS NOT NULL) AS with_flag,
        SUM(response_was_timely = 1) AS timely
    FROM complaints
    WHERE state_abbreviation IS NOT NULL
    GROUP BY state_abbreviation
)
SELECT
    IF(GROUPING(r.region_name) = 1, 'All regions', r.region_name) AS region_name,
    IF(GROUPING(dv.division_name) = 1, 'All divisions', dv.division_name) AS division_name,
    SUM(b.complaint_count) AS complaint_count,
    SUM(b.with_flag) AS complaints_with_timely_flag,
    SUM(b.timely) AS timely_complaints,
    ROUND(100 * SUM(b.timely) / NULLIF(SUM(b.with_flag), 0), 2) AS timely_response_pct
FROM by_state AS b
JOIN states    AS s  ON s.state_abbreviation = b.state_abbreviation
JOIN divisions AS dv ON dv.division_id = s.division_id
JOIN regions   AS r  ON r.region_id = dv.region_id
GROUP BY r.region_name, dv.division_name WITH ROLLUP
ORDER BY GROUPING(r.region_name), r.region_name, GROUPING(dv.division_name), dv.division_name;


-- ----------------------------------------------------------------------
-- Q11. How did complaints about each product category change from year
-- to year, 2020-2024?
-- Uses product categories, so products the CFPB renamed mid-period
-- (for example the two credit reporting names) are added together and
-- the trend is not broken by the rename. Counts every complaint,
-- including those with no state or outside the 52 places.
-- A category with no complaints in a year shows 0 (not a missing row).
--
-- Output (one row per category and year, about 50 rows):
--   category_name                  product category
--   complaint_year                 year the CFPB received the complaint
--   complaint_count                complaints that year (count)
--   pct_of_year_complaints         category share of that year's complaints (%)
--   previous_year_count            complaint_count for the year before (NULL for 2020)
--   yoy_pct_change                 (complaint_count - previous_year_count) / previous_year_count (%)
-- ----------------------------------------------------------------------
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


-- ----------------------------------------------------------------------
-- Q12. Which company receives the most complaints in each state?
-- ROW_NUMBER numbers the companies inside each state from most to
-- fewest complaints, and we keep number 1. Ties go to the company whose
-- name comes first alphabetically.
--
-- Output (52 rows, one per place):
--   state_abbreviation, state_name the place
--   top_company                    company with the most complaints from the state
--   top_company_complaints         that company's complaints from the state, 2020-2024 (count)
--   state_complaints               all complaints from the state, 2020-2024 (count)
--   top_company_pct                top_company_complaints / state_complaints (%)
--   states_where_company_is_top    how many of the 52 places this company tops (count)
-- ----------------------------------------------------------------------
WITH state_company AS (
    SELECT c.state_abbreviation, co.company_name, COUNT(*) AS complaint_count
    FROM complaints AS c
    JOIN companies AS co ON co.company_id = c.company_id
    JOIN states    AS s  ON s.state_abbreviation = c.state_abbreviation
    WHERE s.jurisdiction_type IN ('State', 'District') OR s.state_abbreviation = 'PR'
    GROUP BY c.state_abbreviation, co.company_name
),
ranked AS (
    SELECT
        state_company.*,
        ROW_NUMBER() OVER (PARTITION BY state_abbreviation
                           ORDER BY complaint_count DESC, company_name) AS company_rank,
        SUM(complaint_count) OVER (PARTITION BY state_abbreviation) AS state_complaints
    FROM state_company
)
SELECT
    r.state_abbreviation,
    s.state_name,
    r.company_name AS top_company,
    r.complaint_count AS top_company_complaints,
    r.state_complaints,
    ROUND(100 * r.complaint_count / r.state_complaints, 2) AS top_company_pct,
    COUNT(*) OVER (PARTITION BY r.company_name) AS states_where_company_is_top
FROM ranked AS r
JOIN states AS s ON s.state_abbreviation = r.state_abbreviation
WHERE r.company_rank = 1
ORDER BY r.state_abbreviation;


-- ----------------------------------------------------------------------
-- Q13. In which states do servicemembers and older Americans make up
-- the largest part of the complaints?
-- The CFPB tags a complaint "Servicemember" or "Older American" (or
-- both) when the consumer says so. We count tagged complaints per 1,000
-- complaints from the state. A complaint with both tags counts in both.
--
-- Output (52 rows, one per place, highest servicemember rate first):
--   state_abbreviation, state_name the place
--   complaint_count                all complaints from the state, 2020-2024 (count)
--   servicemember_complaints       complaints tagged Servicemember (count)
--   older_american_complaints      complaints tagged Older American (count)
--   servicemember_per_1000_complaints   servicemember_complaints per 1,000 complaints
--   older_american_per_1000_complaints  older_american_complaints per 1,000 complaints
--   servicemember_rank             1 = highest servicemember rate
--   older_american_rank            1 = highest older American rate
--                                  Both ranks use the unrounded rates, so two
--                                  places tie only if their rates are truly equal.
-- ----------------------------------------------------------------------
WITH totals AS (
    SELECT state_abbreviation, COUNT(*) AS complaint_count
    FROM complaints
    WHERE state_abbreviation IS NOT NULL
    GROUP BY state_abbreviation
),
tagged AS (
    SELECT
        c.state_abbreviation,
        SUM(t.tag_name = 'Servicemember')  AS servicemember_complaints,
        SUM(t.tag_name = 'Older American') AS older_american_complaints
    FROM complaint_tags AS ct
    JOIN tags       AS t ON t.tag_id = ct.tag_id
    JOIN complaints AS c ON c.complaint_id = ct.complaint_id
    WHERE c.state_abbreviation IS NOT NULL
    GROUP BY c.state_abbreviation
),
rates AS (
    SELECT
        s.state_abbreviation,
        s.state_name,
        tot.complaint_count,
        COALESCE(tg.servicemember_complaints, 0)  AS servicemember_complaints,
        COALESCE(tg.older_american_complaints, 0) AS older_american_complaints,
        fn_rate_per_1000(COALESCE(tg.servicemember_complaints, 0), tot.complaint_count)
            AS servicemember_per_1000_complaints,
        fn_rate_per_1000(COALESCE(tg.older_american_complaints, 0), tot.complaint_count)
            AS older_american_per_1000_complaints,
        -- Unrounded shares, used only for ranking (avoids false ties).
        CAST(COALESCE(tg.servicemember_complaints, 0) AS DOUBLE) / tot.complaint_count
            AS raw_servicemember_share,
        CAST(COALESCE(tg.older_american_complaints, 0) AS DOUBLE) / tot.complaint_count
            AS raw_older_american_share
    FROM totals AS tot
    JOIN states AS s ON s.state_abbreviation = tot.state_abbreviation
    LEFT JOIN tagged AS tg ON tg.state_abbreviation = tot.state_abbreviation
    WHERE s.jurisdiction_type IN ('State', 'District') OR s.state_abbreviation = 'PR'
)
SELECT
    state_abbreviation,
    state_name,
    complaint_count,
    servicemember_complaints,
    older_american_complaints,
    servicemember_per_1000_complaints,
    older_american_per_1000_complaints,
    RANK() OVER (ORDER BY raw_servicemember_share DESC)  AS servicemember_rank,
    RANK() OVER (ORDER BY raw_older_american_share DESC) AS older_american_rank
FROM rates
ORDER BY servicemember_rank, state_abbreviation;


-- ----------------------------------------------------------------------
-- Q14. Do complaints from more-educated states arrive through different
-- channels (web, referral, phone, mail)?
-- Submission channel mix in each bachelor's-degree quartile.
--
-- Output (4 rows, one per quartile):
--   bachelors_quartile             1 = least-educated 13 places, 4 = most-educated 13
--   all_complaints                 complaints 2020-2024 in the group (count)
--   web_pct                        submitted on the CFPB website (%)
--   referral_pct                   referred by another agency (%)
--   phone_pct                      submitted by phone (%)
--   postal_mail_pct                submitted by postal mail (%)
--   other_or_unknown_pct           email, fax, any other channel, or blank (%)
-- ----------------------------------------------------------------------
WITH demo AS (
    SELECT *
    FROM v_state_complaint_rates
    WHERE data_period = (SELECT MAX(data_period) FROM state_demographics)
),
quartiles AS (
    SELECT state_abbreviation,
           NTILE(4) OVER (ORDER BY bachelors_degree_or_higher_pct, state_abbreviation) AS bachelors_quartile
    FROM demo
    WHERE bachelors_degree_or_higher_pct IS NOT NULL
),
-- Count per state and channel first (a few hundred rows), then group.
state_channel AS (
    SELECT c.state_abbreviation, ch.channel_name, COUNT(*) AS complaint_count
    FROM complaints AS c
    LEFT JOIN submission_channels AS ch ON ch.channel_id = c.channel_id
    WHERE c.state_abbreviation IS NOT NULL
    GROUP BY c.state_abbreviation, ch.channel_name
),
by_quartile AS (
    SELECT
        q.bachelors_quartile,
        SUM(sc.complaint_count) AS all_complaints,
        SUM(CASE WHEN sc.channel_name = 'Web'         THEN sc.complaint_count ELSE 0 END) AS web,
        SUM(CASE WHEN sc.channel_name = 'Referral'    THEN sc.complaint_count ELSE 0 END) AS referral,
        SUM(CASE WHEN sc.channel_name = 'Phone'       THEN sc.complaint_count ELSE 0 END) AS phone,
        SUM(CASE WHEN sc.channel_name = 'Postal mail' THEN sc.complaint_count ELSE 0 END) AS postal_mail
    FROM state_channel AS sc
    JOIN quartiles AS q ON q.state_abbreviation = sc.state_abbreviation
    GROUP BY q.bachelors_quartile
)
SELECT
    bachelors_quartile,
    all_complaints,
    ROUND(100 * web / all_complaints, 2) AS web_pct,
    ROUND(100 * referral / all_complaints, 2) AS referral_pct,
    ROUND(100 * phone / all_complaints, 2) AS phone_pct,
    ROUND(100 * postal_mail / all_complaints, 2) AS postal_mail_pct,
    ROUND(100 * (all_complaints - web - referral - phone - postal_mail) / all_complaints, 2)
        AS other_or_unknown_pct
FROM by_quartile
ORDER BY bachelors_quartile;


-- ----------------------------------------------------------------------
-- Q15. How fast did complaints grow in each state from 2020 to 2024?
-- Year-over-year (YoY) change for each year, the total change from 2020
-- to 2024, and the compound annual growth rate (CAGR): the steady yearly
-- growth that would turn the 2020 count into the 2024 count.
--   CAGR = (count_2024 / count_2020) ^ (1 / 4) - 1
-- LAG looks up the previous year's count for the YoY columns.
--
-- CAGR uses only the first and last year, so one unusual year at either
-- end moves it a lot. Arkansas is the clearest case: a spike of about
-- 1,000 to 1,200 complaints a month from April to August 2020 (against
-- about 200 in other months, almost all against the three credit bureaus)
-- inflates its 2020 count, so its 2020-2024 CAGR is low. As a robustness
-- check, cagr_2021_2024_pct starts from 2021 instead:
--   CAGR 2021-2024 = (count_2024 / count_2021) ^ (1 / 3) - 1
-- A state whose rank differs a lot between the two CAGRs has an unusual
-- 2020 (or 2021) count.
--
-- Output (52 rows, one per place, fastest CAGR first):
--   state_abbreviation, state_name the place
--   complaints_2020                complaints received in 2020 (count)
--   complaints_2021                complaints received in 2021 (count)
--   complaints_2024                complaints received in 2024 (count)
--   yoy_2021_pct ... yoy_2024_pct  change from the year before (%), e.g. 2021 vs 2020
--   total_change_pct               (complaints_2024 - complaints_2020) / complaints_2020 (%)
--   cagr_pct                       compound annual growth rate, 2020 to 2024 (% per year)
--   cagr_2021_2024_pct             compound annual growth rate, 2021 to 2024 (% per year)
-- ----------------------------------------------------------------------
WITH params AS (
    -- alt_start_year is the first year of the robustness CAGR.
    SELECT 2020 AS start_year, 2021 AS alt_start_year, 2024 AS end_year
),
yearly AS (
    SELECT c.state_abbreviation, YEAR(c.date_received) AS complaint_year, COUNT(*) AS complaint_count
    FROM complaints AS c
    JOIN states AS s ON s.state_abbreviation = c.state_abbreviation
    WHERE s.jurisdiction_type IN ('State', 'District') OR s.state_abbreviation = 'PR'
    GROUP BY c.state_abbreviation, YEAR(c.date_received)
),
with_yoy AS (
    SELECT
        yearly.*,
        ROUND(100 * (complaint_count - LAG(complaint_count) OVER w)
                  / LAG(complaint_count) OVER w, 2) AS yoy_pct
    FROM yearly
    WINDOW w AS (PARTITION BY state_abbreviation ORDER BY complaint_year)
),
per_state AS (
    -- Turn the yearly rows into one row per state (a "pivot").
    SELECT
        y.state_abbreviation,
        SUM(CASE WHEN y.complaint_year = p.start_year THEN y.complaint_count END) AS complaints_start,
        SUM(CASE WHEN y.complaint_year = p.alt_start_year THEN y.complaint_count END) AS complaints_alt_start,
        SUM(CASE WHEN y.complaint_year = p.end_year   THEN y.complaint_count END) AS complaints_end,
        MAX(CASE WHEN y.complaint_year = 2021 THEN y.yoy_pct END) AS yoy_2021_pct,
        MAX(CASE WHEN y.complaint_year = 2022 THEN y.yoy_pct END) AS yoy_2022_pct,
        MAX(CASE WHEN y.complaint_year = 2023 THEN y.yoy_pct END) AS yoy_2023_pct,
        MAX(CASE WHEN y.complaint_year = 2024 THEN y.yoy_pct END) AS yoy_2024_pct,
        p.end_year - p.start_year AS years_between,
        p.end_year - p.alt_start_year AS alt_years_between
    FROM with_yoy AS y
    CROSS JOIN params AS p
    GROUP BY y.state_abbreviation, p.start_year, p.alt_start_year, p.end_year
)
SELECT
    ps.state_abbreviation,
    s.state_name,
    ps.complaints_start     AS complaints_2020,
    ps.complaints_alt_start AS complaints_2021,
    ps.complaints_end       AS complaints_2024,
    ps.yoy_2021_pct,
    ps.yoy_2022_pct,
    ps.yoy_2023_pct,
    ps.yoy_2024_pct,
    ROUND(100 * (ps.complaints_end - ps.complaints_start) / ps.complaints_start, 2) AS total_change_pct,
    -- CAST AS DOUBLE keeps full precision (plain / on whole numbers keeps only 4 decimals).
    ROUND(100 * (POW(CAST(ps.complaints_end AS DOUBLE) / ps.complaints_start,
                     1.0 / ps.years_between) - 1), 2) AS cagr_pct,
    ROUND(100 * (POW(CAST(ps.complaints_end AS DOUBLE) / ps.complaints_alt_start,
                     1.0 / ps.alt_years_between) - 1), 2) AS cagr_2021_2024_pct
FROM per_state AS ps
JOIN states AS s ON s.state_abbreviation = ps.state_abbreviation
ORDER BY cagr_pct DESC, ps.state_abbreviation;
