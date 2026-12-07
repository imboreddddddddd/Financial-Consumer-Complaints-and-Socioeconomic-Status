-- Analysis views. Use these instead of joining the raw tables by hand.
-- Column names are plain English, and names replace ID numbers.
-- Safe to run more than once (CREATE OR REPLACE).
--
-- Which complaints each view includes:
--   * v_state_complaint_rates and v_state_product_mix compute rates per
--     1,000 residents, so they only include places with Census
--     demographics (the 50 states, DC and Puerto Rico).
--   * v_state_company_responses includes every recognised place code
--     (territories and military codes too). Filter on jurisdiction_type
--     if you only want some of them.
--   * v_complaints_detail includes every complaint, even those with no state.
--
-- If state_demographics ever holds more than one data_period, the
-- per-capita views return one row per state per period. Filter on
-- data_period to pick one.

-- No USE statement on purpose: src/load_db.py connects to the database
-- named by DB_NAME in .env. In MySQL Workbench, select the database first
-- (double-click it in the schema list), then run this file.


-- ----------------------------------------------------------------------
-- One row per state: demographics, complaint count and complaint rate.
-- Complaints are counted first in a subquery, then joined to the states,
-- which is faster than joining millions of complaints and grouping after.
-- ----------------------------------------------------------------------
CREATE OR REPLACE VIEW v_state_complaint_rates AS
SELECT
    s.state_name,
    s.state_abbreviation,
    s.jurisdiction_type,
    r.region_name,
    dv.division_name,
    d.data_period,
    d.total_population,
    d.median_household_income_usd,
    d.poverty_rate_pct,
    d.bachelors_degree_or_higher_pct,
    d.unemployment_rate_pct,
    COALESCE(cc.complaint_count, 0) AS complaint_count,
    ROUND(1000 * COALESCE(cc.complaint_count, 0) / d.total_population, 3) AS complaints_per_1000_residents
FROM states AS s
JOIN state_demographics AS d ON d.state_abbreviation = s.state_abbreviation
LEFT JOIN divisions AS dv ON dv.division_id = s.division_id
LEFT JOIN regions   AS r  ON r.region_id = dv.region_id
LEFT JOIN (
    SELECT state_abbreviation, COUNT(*) AS complaint_count
    FROM complaints
    WHERE state_abbreviation IS NOT NULL
    GROUP BY state_abbreviation
) AS cc ON cc.state_abbreviation = s.state_abbreviation;


-- ----------------------------------------------------------------------
-- One row per state and product: complaint count, share of the state's
-- complaints, and rate per 1,000 residents. The product category is
-- included so renamed products can be added together.
-- ----------------------------------------------------------------------
CREATE OR REPLACE VIEW v_state_product_mix AS
SELECT
    s.state_name,
    s.state_abbreviation,
    d.data_period,
    pc.category_name,
    p.product_name,
    COUNT(*) AS complaint_count,
    ROUND(100 * COUNT(*) / SUM(COUNT(*)) OVER (PARTITION BY s.state_abbreviation, d.data_period), 2)
        AS pct_of_state_complaints,
    ROUND(1000 * COUNT(*) / d.total_population, 3) AS complaints_per_1000_residents
FROM complaints AS c
JOIN states             AS s  ON s.state_abbreviation = c.state_abbreviation
JOIN state_demographics AS d  ON d.state_abbreviation = s.state_abbreviation
JOIN sub_products       AS sp ON sp.sub_product_id = c.sub_product_id
JOIN products           AS p  ON p.product_id = sp.product_id
JOIN product_categories AS pc ON pc.category_id = p.category_id
GROUP BY s.state_name, s.state_abbreviation, d.data_period, d.total_population,
         pc.category_name, p.product_name;


-- ----------------------------------------------------------------------
-- One row per state and company response: complaint count and share of
-- the state's complaints. Complaints with no response yet show as
-- 'Not recorded'.
-- ----------------------------------------------------------------------
CREATE OR REPLACE VIEW v_state_company_responses AS
SELECT
    s.state_name,
    s.state_abbreviation,
    s.jurisdiction_type,
    COALESCE(cr.response_name, 'Not recorded') AS company_response_to_consumer,
    COUNT(*) AS complaint_count,
    ROUND(100 * COUNT(*) / SUM(COUNT(*)) OVER (PARTITION BY s.state_abbreviation), 2)
        AS pct_of_state_complaints
FROM complaints AS c
JOIN states AS s ON s.state_abbreviation = c.state_abbreviation
LEFT JOIN company_responses AS cr ON cr.response_id = c.response_id
GROUP BY s.state_name, s.state_abbreviation, s.jurisdiction_type,
         COALESCE(cr.response_name, 'Not recorded');


-- ----------------------------------------------------------------------
-- One row per complaint with every ID replaced by its name.
-- Optional values (state, channel, responses) use LEFT JOIN so complaints
-- without them still appear, with NULL in those columns.
-- tags lists all of a complaint's tags, separated by ', '.
-- ----------------------------------------------------------------------
CREATE OR REPLACE VIEW v_complaints_detail AS
SELECT
    c.complaint_id,
    c.date_received,
    c.date_sent_to_company,
    pc.category_name,
    p.product_name,
    sp.sub_product_name,
    i.issue_name,
    i.sub_issue_name,
    co.company_name,
    c.state_abbreviation,
    s.state_name,
    s.jurisdiction_type,
    r.region_name,
    dv.division_name,
    c.zip_code,
    (SELECT GROUP_CONCAT(t.tag_name ORDER BY t.tag_name SEPARATOR ', ')
       FROM complaint_tags AS ct
       JOIN tags AS t ON t.tag_id = ct.tag_id
      WHERE ct.complaint_id = c.complaint_id) AS tags,
    ch.channel_name         AS submitted_via,
    cr.response_name        AS company_response_to_consumer,
    pr.public_response_text AS company_public_response,
    c.response_was_timely
FROM complaints AS c
JOIN sub_products       AS sp ON sp.sub_product_id = c.sub_product_id
JOIN products           AS p  ON p.product_id = sp.product_id
JOIN product_categories AS pc ON pc.category_id = p.category_id
JOIN issues             AS i  ON i.issue_id = c.issue_id
JOIN companies          AS co ON co.company_id = c.company_id
LEFT JOIN states              AS s  ON s.state_abbreviation = c.state_abbreviation
LEFT JOIN divisions           AS dv ON dv.division_id = s.division_id
LEFT JOIN regions             AS r  ON r.region_id = dv.region_id
LEFT JOIN submission_channels AS ch ON ch.channel_id = c.channel_id
LEFT JOIN company_responses   AS cr ON cr.response_id = c.response_id
LEFT JOIN public_responses    AS pr ON pr.public_response_id = c.public_response_id;
