-- Clean the staging data in stg_complaints and load it into the final tables.
-- Run after src/load_cfpb.py has filled stg_complaints.
--
-- Load order (parents before children, so every foreign key has a match):
--   1. product_categories, products, sub_products
--   2. issues, companies, submission_channels, company_responses,
--      public_responses, tags
--   3. complaints
--   4. complaint_tags
--
-- Cleaning rules:
--   * Only complaints received 2020-01-01 to 2024-12-31 are loaded.
--     The same date filter is used in every step, so lookup tables only
--     hold values that real complaints use.
--   * Timestamps like 2020-01-01T00:10:33.000Z become plain dates
--     (the first 10 characters).
--   * Extra spaces are trimmed from every text value.
--   * Blank product, sub-product, issue, sub-issue or company becomes
--     'Not specified', because those foreign keys cannot be NULL.
--   * Blank channel, company response or public response becomes NULL.
--   * State: codes found in the states table are kept.
--     'UNITED STATES MINOR OUTLYING ISLANDS' becomes 'UM'.
--     Anything else (blank or unknown) becomes NULL.
--     A complaint is never dropped because of its state.
--   * timely: 'Yes' becomes 1, 'No' becomes 0, anything else NULL.
--   * Tags like 'Older American, Servicemember' are split into one
--     complaint_tags row per tag.
--   * If the same complaint_id appears twice in staging, it is loaded
--     once. The reconciliation at the end shows how many duplicates exist.
--
-- Why LEFT JOIN: an inner join silently drops a complaint when a lookup
-- has no match. A LEFT JOIN keeps the complaint and leaves the ID NULL.
-- For the NOT NULL columns, a NULL makes the insert fail loudly instead,
-- which is what we want.
--
-- If this file fails partway:
--   Step 0 empties the final tables with TRUNCATE, and TRUNCATE saves
--   (commits) right away, so it cannot be undone. Everything after it
--   runs in one transaction, so a failure rolls back every insert.
--   Result: the final tables are left EMPTY (never half loaded).
--   Fix the error and rerun src/load_db.py.
--   Why not DELETE inside the transaction instead? A full rebuild runs
--   create_schema.sql first, which drops every table anyway, so there is
--   no old data left to protect. DELETE of about 5.7 million rows in one
--   transaction would be much slower and fill the undo log.
--
-- Speed: every lookup join below matches on a UNIQUE key of the lookup
-- table (for example sub_products (product_id, sub_product_name)), so
-- MySQL finds each match with one index lookup instead of a table scan.

-- No USE statement on purpose: src/load_db.py connects to the database
-- named by DB_NAME in .env. In MySQL Workbench, select the database first
-- (double-click it in the schema list), then run this file.

-- READ COMMITTED lets MySQL read stg_complaints without locking millions
-- of staging rows during the big INSERT ... SELECT.
SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED;


-- ----------------------------------------------------------------------
-- Step 0: empty the final tables
-- TRUNCATE is much faster than DELETE on millions of rows and restarts
-- the AUTO_INCREMENT IDs at 1. Foreign key checks must be off for
-- TRUNCATE to work on parent tables.
-- TRUNCATE commits immediately, so it is NOT part of the transaction
-- below: if a later step fails, these tables stay empty.
-- In a full rebuild the tables are already empty (create_schema.sql just
-- made them), so this step only matters when the file is run on its own.
-- ----------------------------------------------------------------------
SET FOREIGN_KEY_CHECKS = 0;
TRUNCATE TABLE complaint_tags;
TRUNCATE TABLE complaints;
TRUNCATE TABLE tags;
TRUNCATE TABLE public_responses;
TRUNCATE TABLE company_responses;
TRUNCATE TABLE submission_channels;
TRUNCATE TABLE companies;
TRUNCATE TABLE issues;
TRUNCATE TABLE sub_products;
TRUNCATE TABLE products;
TRUNCATE TABLE product_categories;
SET FOREIGN_KEY_CHECKS = 1;

-- A small temporary table that pairs each raw product name with its
-- category. It disappears when the connection closes.
DROP TEMPORARY TABLE IF EXISTS tmp_product_map;
CREATE TEMPORARY TABLE tmp_product_map (
    product_name   VARCHAR(150) NOT NULL,
    category_name  VARCHAR(150) NOT NULL,
    PRIMARY KEY (product_name)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;


-- Everything from here to COMMIT is one transaction: if any statement
-- fails, none of the rows are kept, so we never end up with half a load.
-- (The tables were emptied above, so after a failure they are empty.)
START TRANSACTION;


-- ----------------------------------------------------------------------
-- Step 1: products and categories
-- ----------------------------------------------------------------------

-- Map each distinct product name to a category.
-- The CFPB renamed these products during 2020-2024, so the old and new
-- names share one category. Every other product is its own category.
INSERT INTO tmp_product_map (product_name, category_name)
SELECT
    p.product_name,
    CASE
        WHEN p.product_name IN (
            'Credit reporting or other personal consumer reports',
            'Credit reporting, credit repair services, or other personal consumer reports')
            THEN 'Credit reporting'
        WHEN p.product_name IN (
            'Credit card or prepaid card',
            'Credit card',
            'Prepaid card')
            THEN 'Credit card or prepaid card'
        WHEN p.product_name IN (
            'Payday loan, title loan, or personal loan',
            'Payday loan, title loan, personal loan, or advance loan')
            THEN 'Payday, title, or personal loan'
        ELSE p.product_name
    END
FROM (
    SELECT DISTINCT COALESCE(NULLIF(TRIM(product), ''), 'Not specified') AS product_name
    FROM stg_complaints
    WHERE LEFT(TRIM(date_received), 10) BETWEEN '2020-01-01' AND '2024-12-31'
) AS p;

INSERT INTO product_categories (category_name)
SELECT DISTINCT category_name
FROM tmp_product_map;

INSERT INTO products (product_name, category_id)
SELECT m.product_name, pc.category_id
FROM tmp_product_map AS m
JOIN product_categories AS pc ON pc.category_name = m.category_name;

-- Each distinct (product, sub-product) pair. A blank sub-product becomes
-- 'Not specified' under its own product.
INSERT INTO sub_products (product_id, sub_product_name)
SELECT DISTINCT
    p.product_id,
    COALESCE(NULLIF(TRIM(s.sub_product), ''), 'Not specified')
FROM stg_complaints AS s
JOIN products AS p
  ON p.product_name = COALESCE(NULLIF(TRIM(s.product), ''), 'Not specified')
WHERE LEFT(TRIM(s.date_received), 10) BETWEEN '2020-01-01' AND '2024-12-31';


-- ----------------------------------------------------------------------
-- Step 2: other lookup tables
-- ----------------------------------------------------------------------

-- Each distinct (issue, sub-issue) pair.
INSERT INTO issues (issue_name, sub_issue_name)
SELECT DISTINCT
    COALESCE(NULLIF(TRIM(issue), ''), 'Not specified'),
    COALESCE(NULLIF(TRIM(sub_issue), ''), 'Not specified')
FROM stg_complaints
WHERE LEFT(TRIM(date_received), 10) BETWEEN '2020-01-01' AND '2024-12-31';

-- Each distinct company. A blank company becomes 'Not specified'.
-- company_name uses a case-insensitive collation, so spellings that differ
-- only in upper/lower case or accents (for example 'OneMain Finance
-- Corporation' and 'ONEMAIN FINANCE CORPORATION') count as ONE company.
-- To make the stored spelling predictable, we keep the spelling used by
-- the most complaints:
--   1. counts: one row per exact spelling (COLLATE utf8mb4_bin compares
--      the exact characters) with its number of complaints.
--   2. ROW_NUMBER numbers the spellings inside each case-insensitive group,
--      most complaints first (ties: alphabetical by exact characters).
--   3. Only spelling number 1 of each group is inserted.
-- The complaints join further down is case-insensitive too, so every
-- complaint still finds its company.
INSERT INTO companies (company_name)
SELECT ranked.company_name
FROM (
    SELECT
        counts.company_name,
        ROW_NUMBER() OVER (
            PARTITION BY counts.company_name COLLATE utf8mb4_unicode_ci
            ORDER BY counts.complaint_count DESC,
                     counts.company_name COLLATE utf8mb4_bin
        ) AS spelling_rank
    FROM (
        SELECT
            COALESCE(NULLIF(TRIM(company), ''), 'Not specified') COLLATE utf8mb4_bin AS company_name,
            COUNT(*) AS complaint_count
        FROM stg_complaints
        WHERE LEFT(TRIM(date_received), 10) BETWEEN '2020-01-01' AND '2024-12-31'
        GROUP BY 1
    ) AS counts
) AS ranked
WHERE ranked.spelling_rank = 1;

-- Each distinct submission channel (blank values are skipped).
INSERT INTO submission_channels (channel_name)
SELECT DISTINCT TRIM(submitted_via)
FROM stg_complaints
WHERE LEFT(TRIM(date_received), 10) BETWEEN '2020-01-01' AND '2024-12-31'
  AND NULLIF(TRIM(submitted_via), '') IS NOT NULL;

-- Each distinct company response (blank values are skipped).
INSERT INTO company_responses (response_name)
SELECT DISTINCT TRIM(company_response)
FROM stg_complaints
WHERE LEFT(TRIM(date_received), 10) BETWEEN '2020-01-01' AND '2024-12-31'
  AND NULLIF(TRIM(company_response), '') IS NOT NULL;

-- Each distinct public response (blank values are skipped).
INSERT INTO public_responses (public_response_text)
SELECT DISTINCT TRIM(company_public_response)
FROM stg_complaints
WHERE LEFT(TRIM(date_received), 10) BETWEEN '2020-01-01' AND '2024-12-31'
  AND NULLIF(TRIM(company_public_response), '') IS NOT NULL;

-- Each single tag value.
-- The raw tags column can hold a list such as 'Older American, Servicemember'.
-- The small numbers list (1 to 5) picks the 1st, 2nd, ... item of each list:
-- SUBSTRING_INDEX(list, ',', n) keeps everything before the n-th comma, and
-- SUBSTRING_INDEX(..., ',', -1) keeps the last item of that piece.
-- The CFPB only has two tag values, so 5 slots is more than enough.
-- Step 4 (complaint_tags) uses exactly the same split, so every tag found
-- here is also matched there, whatever the spacing around the commas.
-- Empty items (from a list like 'Servicemember,') are skipped.
INSERT INTO tags (tag_name)
SELECT DISTINCT items.tag_name
FROM (
    SELECT TRIM(SUBSTRING_INDEX(SUBSTRING_INDEX(d.tags, ',', n.n), ',', -1)) AS tag_name
    FROM (
        SELECT DISTINCT tags
        FROM stg_complaints
        WHERE LEFT(TRIM(date_received), 10) BETWEEN '2020-01-01' AND '2024-12-31'
          AND NULLIF(TRIM(tags), '') IS NOT NULL
    ) AS d
    JOIN (SELECT 1 AS n UNION ALL SELECT 2 UNION ALL SELECT 3
          UNION ALL SELECT 4 UNION ALL SELECT 5) AS n
      -- Number of items in the list = number of commas + 1.
      ON n.n <= 1 + CHAR_LENGTH(d.tags) - CHAR_LENGTH(REPLACE(d.tags, ',', ''))
) AS items
WHERE items.tag_name <> '';


-- ----------------------------------------------------------------------
-- Step 3: complaints
-- ----------------------------------------------------------------------
INSERT INTO complaints (
    complaint_id,
    date_received,
    date_sent_to_company,
    sub_product_id,
    issue_id,
    company_id,
    state_abbreviation,
    zip_code,
    channel_id,
    response_id,
    public_response_id,
    response_was_timely
)
SELECT
    CAST(TRIM(s.complaint_id) AS UNSIGNED),

    -- Keep only the date part of each timestamp.
    STR_TO_DATE(LEFT(TRIM(s.date_received), 10), '%Y-%m-%d'),
    STR_TO_DATE(LEFT(NULLIF(TRIM(s.date_sent_to_company), ''), 10), '%Y-%m-%d'),

    sp.sub_product_id,
    i.issue_id,
    co.company_id,

    -- Known codes come from the states join. The one spelled-out name in
    -- the data is mapped by hand. Everything else becomes NULL.
    CASE
        WHEN UPPER(TRIM(s.state)) = 'UNITED STATES MINOR OUTLYING ISLANDS' THEN 'UM'
        ELSE st.state_abbreviation
    END,

    NULLIF(TRIM(s.zip_code), ''),
    ch.channel_id,
    cr.response_id,
    pr.public_response_id,

    -- Convert Yes/No to 1/0.
    CASE TRIM(s.timely) WHEN 'Yes' THEN 1 WHEN 'No' THEN 0 END
FROM stg_complaints AS s
LEFT JOIN products AS p
       ON p.product_name = COALESCE(NULLIF(TRIM(s.product), ''), 'Not specified')
LEFT JOIN sub_products AS sp
       ON sp.product_id = p.product_id
      AND sp.sub_product_name = COALESCE(NULLIF(TRIM(s.sub_product), ''), 'Not specified')
LEFT JOIN issues AS i
       ON i.issue_name = COALESCE(NULLIF(TRIM(s.issue), ''), 'Not specified')
      AND i.sub_issue_name = COALESCE(NULLIF(TRIM(s.sub_issue), ''), 'Not specified')
LEFT JOIN companies AS co
       ON co.company_name = COALESCE(NULLIF(TRIM(s.company), ''), 'Not specified')
LEFT JOIN states AS st
       ON st.state_abbreviation = UPPER(TRIM(s.state))
LEFT JOIN submission_channels AS ch
       ON ch.channel_name = NULLIF(TRIM(s.submitted_via), '')
LEFT JOIN company_responses AS cr
       ON cr.response_name = NULLIF(TRIM(s.company_response), '')
LEFT JOIN public_responses AS pr
       ON pr.public_response_text = NULLIF(TRIM(s.company_public_response), '')
WHERE LEFT(TRIM(s.date_received), 10) BETWEEN '2020-01-01' AND '2024-12-31'
-- If a complaint_id shows up twice, keep the first row and skip the copy.
-- (This only skips duplicate IDs. Any other error still stops the load.)
ON DUPLICATE KEY UPDATE complaint_id = complaints.complaint_id;


-- ----------------------------------------------------------------------
-- Step 4: complaint_tags
-- Splits each complaint's tag list with the same numbers-list split used
-- for the tags table in Step 2: item n is
-- TRIM(SUBSTRING_INDEX(SUBSTRING_INDEX(list, ',', n), ',', -1)).
-- Each item is then matched to its tag by name. Because both steps trim
-- every item the same way, a list such as 'Older American ,  Servicemember'
-- still gives 2 rows.
-- DISTINCT drops repeats (a tag listed twice, or a duplicate complaint_id).
-- ----------------------------------------------------------------------
INSERT INTO complaint_tags (complaint_id, tag_id)
SELECT DISTINCT
    CAST(TRIM(s.complaint_id) AS UNSIGNED),
    t.tag_id
FROM stg_complaints AS s
JOIN (SELECT 1 AS n UNION ALL SELECT 2 UNION ALL SELECT 3
      UNION ALL SELECT 4 UNION ALL SELECT 5) AS n
  ON n.n <= 1 + CHAR_LENGTH(s.tags) - CHAR_LENGTH(REPLACE(s.tags, ',', ''))
JOIN tags AS t
  ON t.tag_name = TRIM(SUBSTRING_INDEX(SUBSTRING_INDEX(s.tags, ',', n.n), ',', -1))
WHERE LEFT(TRIM(s.date_received), 10) BETWEEN '2020-01-01' AND '2024-12-31'
  AND NULLIF(TRIM(s.tags), '') IS NOT NULL;

COMMIT;

DROP TEMPORARY TABLE IF EXISTS tmp_product_map;


-- ----------------------------------------------------------------------
-- Reconciliation: compare staging and final counts
-- Expect final_complaints = distinct_staging_ids_in_range and
-- missing_complaints = 0. duplicate_staging_rows shows how many staging
-- rows were skipped as copies of an ID already loaded.
-- ----------------------------------------------------------------------
SELECT
    stg.staging_rows_total,
    stg.staging_rows_in_range,
    stg.distinct_staging_ids_in_range,
    stg.staging_rows_in_range - stg.distinct_staging_ids_in_range AS duplicate_staging_rows,
    fin.final_complaints,
    stg.distinct_staging_ids_in_range - fin.final_complaints      AS missing_complaints,
    fin.null_state_complaints,
    (SELECT COUNT(*) FROM complaint_tags)                         AS complaint_tag_rows
FROM (
    SELECT
        COUNT(*) AS staging_rows_total,
        SUM(LEFT(TRIM(date_received), 10) BETWEEN '2020-01-01' AND '2024-12-31') AS staging_rows_in_range,
        COUNT(DISTINCT CASE
                  WHEN LEFT(TRIM(date_received), 10) BETWEEN '2020-01-01' AND '2024-12-31'
                  THEN complaint_id END) AS distinct_staging_ids_in_range
    FROM stg_complaints
) AS stg
CROSS JOIN (
    SELECT
        COUNT(*) AS final_complaints,
        SUM(state_abbreviation IS NULL) AS null_state_complaints
    FROM complaints
) AS fin;

-- Row counts for every lookup table.
SELECT 'product_categories' AS table_name, COUNT(*) AS row_count FROM product_categories
UNION ALL SELECT 'products',            COUNT(*) FROM products
UNION ALL SELECT 'sub_products',        COUNT(*) FROM sub_products
UNION ALL SELECT 'issues',              COUNT(*) FROM issues
UNION ALL SELECT 'companies',           COUNT(*) FROM companies
UNION ALL SELECT 'submission_channels', COUNT(*) FROM submission_channels
UNION ALL SELECT 'company_responses',   COUNT(*) FROM company_responses
UNION ALL SELECT 'public_responses',    COUNT(*) FROM public_responses
UNION ALL SELECT 'tags',                COUNT(*) FROM tags;
