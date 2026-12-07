-- Stored programs: functions, procedures, triggers, an event, and the
-- audit table the triggers write to.
--
-- What is in this file (run it after create_views.sql):
--   Table      complaint_response_audit         history of company response changes
--   Function   fn_rate_per_1000                 complaints per 1,000 people (NULL safe)
--   Procedure  sp_state_profile                 four result sets describing one state
--   Procedure  sp_compare_category_by_income    one product category across income quartiles
--   Procedure  sp_reassign_company_response     changes a complaint's response in a TRANSACTION
--   Procedure  sp_validate_demographics         shared checks used by the two triggers below
--   Trigger    trg_complaints_response_audit    AFTER UPDATE on complaints: logs response changes
--   Trigger    trg_demographics_before_insert   BEFORE INSERT on state_demographics: rejects bad values
--   Trigger    trg_demographics_before_update   BEFORE UPDATE on state_demographics: rejects bad values
--   Event      ev_purge_old_response_audit      daily clean-up of audit rows older than 2 years
--
-- How to run it:
--   * src/load_db.py runs it automatically after create_views.sql.
--   * MySQL Workbench or the mysql client: run the whole file as is.
--
-- About DELIMITER:
--   A procedure body contains semicolons, so the mysql client would stop
--   reading at the first one. "DELIMITER $$" tells the client to treat $$
--   as the end of a statement instead, and "DELIMITER ;" switches back.
--   DELIMITER is a client command, not SQL, so load_db.py splits this file
--   on the DELIMITER lines itself before sending it to MySQL.
--   Do not write $$ anywhere else in this file (not even in comments
--   inside a $$ block), because the splitter cuts on every $$.
--
-- Safe to run more than once: every object is dropped first.
-- The audit table is dropped and recreated too, so its rows are lost on rerun.

-- No USE statement on purpose: src/load_db.py connects to the database
-- named by DB_NAME in .env. In MySQL Workbench, select the database first
-- (double-click it in the schema list), then run this file.


-- ----------------------------------------------------------------------
-- Drop old versions so the file can be rerun
-- ----------------------------------------------------------------------
DROP EVENT     IF EXISTS ev_purge_old_response_audit;
DROP TRIGGER   IF EXISTS trg_complaints_response_audit;
DROP TRIGGER   IF EXISTS trg_demographics_before_insert;
DROP TRIGGER   IF EXISTS trg_demographics_before_update;
DROP PROCEDURE IF EXISTS sp_state_profile;
DROP PROCEDURE IF EXISTS sp_compare_category_by_income;
DROP PROCEDURE IF EXISTS sp_reassign_company_response;
DROP PROCEDURE IF EXISTS sp_validate_demographics;
DROP FUNCTION  IF EXISTS fn_rate_per_1000;
DROP TABLE     IF EXISTS complaint_response_audit;


-- ----------------------------------------------------------------------
-- Audit table (the 16th table)
-- One row each time a complaint's company response changes.
-- Filled only by the trigger trg_complaints_response_audit.
--
-- Note for reruns of load_db.py: create_schema.sql drops this table along
-- with complaints, and this file creates it again (empty).
-- ----------------------------------------------------------------------
CREATE TABLE complaint_response_audit (
    audit_id         BIGINT       NOT NULL AUTO_INCREMENT COMMENT 'Unique audit row ID',
    complaint_id     BIGINT       NOT NULL COMMENT 'Complaint whose company response changed',
    old_response_id  INT          NULL     COMMENT 'Response before the change. NULL if there was none',
    new_response_id  INT          NULL     COMMENT 'Response after the change. NULL if it was cleared',
    changed_at       TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT 'When the change was made (server time)',
    changed_by       VARCHAR(288) NOT NULL COMMENT 'MySQL account that made the change (user@host)',
    PRIMARY KEY (audit_id),
    KEY ix_audit_complaint (complaint_id),
    KEY ix_audit_changed_at (changed_at),
    CONSTRAINT fk_audit_complaint    FOREIGN KEY (complaint_id)    REFERENCES complaints (complaint_id),
    CONSTRAINT fk_audit_old_response FOREIGN KEY (old_response_id) REFERENCES company_responses (response_id),
    CONSTRAINT fk_audit_new_response FOREIGN KEY (new_response_id) REFERENCES company_responses (response_id)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
  COMMENT = 'History of changes to complaints.response_id, written by a trigger';


DELIMITER $$

-- ----------------------------------------------------------------------
-- FUNCTION fn_rate_per_1000(complaint_count, population)
-- Returns complaints per 1,000 people, rounded to 3 decimals.
-- Returns NULL instead of an error when either input is NULL or the
-- population is 0 or negative (you cannot divide by zero).
-- Example: fn_rate_per_1000(2500, 1000000) returns 2.500
-- ----------------------------------------------------------------------
CREATE FUNCTION fn_rate_per_1000(complaint_count BIGINT, population BIGINT)
RETURNS DECIMAL(10,3)
DETERMINISTIC
NO SQL
COMMENT 'Complaints per 1,000 people. NULL if an input is NULL or population <= 0'
BEGIN
    IF complaint_count IS NULL OR population IS NULL OR population <= 0 THEN
        RETURN NULL;
    END IF;
    RETURN ROUND(1000 * complaint_count / population, 3);
END$$


-- ----------------------------------------------------------------------
-- PROCEDURE sp_state_profile(p_state)
-- Shows a profile of one state, territory or military code in four
-- result sets:
--   1. Census demographics, complaint count, complaints per 1,000
--      residents and the state's rank among the places with demographics
--      (rank 1 = highest rate). Places without Census data show NULLs.
--   2. Product category mix: count and % of the state's complaints,
--      next to the national % for comparison. "National" here means the
--      52 places with Census demographics (50 states, DC, Puerto Rico),
--      the same base that queries Q6 and Q8 in queries/queries.sql use.
--      Territories, military codes and complaints with no state are left
--      out of the national %.
--   3. Company response mix: count and % of the state's complaints.
--   4. The 5 companies with the most complaints in the state.
-- Stops with an error if the code is not in the states table.
-- Example: CALL sp_state_profile('MA');
-- ----------------------------------------------------------------------
CREATE PROCEDURE sp_state_profile(IN p_state VARCHAR(60))
COMMENT 'Demographics, rate, rank, category mix, response mix and top 5 companies for one state'
BEGIN
    -- p_state is wider than 2 characters on purpose: input such as ' ma'
    -- or 'Mass' then reaches the check below and gets a clear message
    -- instead of a "Data too long" error.
    DECLARE v_state  VARCHAR(60);
    DECLARE v_period VARCHAR(40);
    DECLARE v_total  BIGINT;
    DECLARE v_msg    VARCHAR(128);

    -- Accept lower case and stray spaces, e.g. ' ma' becomes 'MA'.
    SET v_state = UPPER(TRIM(p_state));

    -- Input check: the code must exist in the states table.
    IF v_state IS NULL OR NOT EXISTS (SELECT 1 FROM states WHERE state_abbreviation = v_state) THEN
        SET v_msg = CONCAT('Unknown state code: ', LEFT(COALESCE(p_state, 'NULL'), 20),
                           '. Use a two-letter code from the states table, e.g. MA.');
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_msg;
    END IF;

    -- Use the newest Census period if more than one is ever loaded.
    SET v_period = (SELECT MAX(data_period) FROM state_demographics);

    -- Complaint count for this state, used for the percentages below.
    SET v_total = (SELECT COUNT(*) FROM complaints WHERE state_abbreviation = v_state);

    -- Result 1: demographics, complaint rate and rank.
    SELECT
        s.state_abbreviation,
        s.state_name,
        s.jurisdiction_type,
        r.region_name,
        dv.division_name,
        d.data_period,
        d.total_population,
        d.median_household_income_usd,
        d.poverty_rate_pct,
        d.bachelors_degree_or_higher_pct,
        d.unemployment_rate_pct,
        v_total AS complaint_count,
        fn_rate_per_1000(v_total, d.total_population) AS complaints_per_1000_residents,
        rk.rate_rank,
        rk.places_ranked
    FROM states AS s
    LEFT JOIN divisions AS dv ON dv.division_id = s.division_id
    LEFT JOIN regions   AS r  ON r.region_id = dv.region_id
    LEFT JOIN state_demographics AS d
           ON d.state_abbreviation = s.state_abbreviation AND d.data_period = v_period
    LEFT JOIN (
        -- Rank every place with demographics first, then keep this state.
        SELECT state_abbreviation,
               RANK() OVER (ORDER BY complaints_per_1000_residents DESC) AS rate_rank,
               COUNT(*) OVER () AS places_ranked
        FROM v_state_complaint_rates
        WHERE data_period = v_period
    ) AS rk ON rk.state_abbreviation = s.state_abbreviation
    WHERE s.state_abbreviation = v_state;

    -- Result 2: product category mix compared with the whole country.
    SELECT
        st.category_name,
        st.complaint_count,
        ROUND(100 * st.complaint_count / v_total, 2) AS pct_of_state_complaints,
        nat.pct_of_national_complaints
    FROM (
        SELECT pc.category_name, COUNT(*) AS complaint_count
        FROM complaints AS c
        JOIN sub_products       AS sp ON sp.sub_product_id = c.sub_product_id
        JOIN products           AS p  ON p.product_id = sp.product_id
        JOIN product_categories AS pc ON pc.category_id = p.category_id
        WHERE c.state_abbreviation = v_state
        GROUP BY pc.category_name
    ) AS st
    JOIN (
        -- National share = the 52 places with Census demographics, to match
        -- the queries. The join to state_demographics drops territories,
        -- military codes and complaints with no state.
        SELECT pc.category_name,
               ROUND(100 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) AS pct_of_national_complaints
        FROM complaints AS c
        JOIN state_demographics AS d
          ON d.state_abbreviation = c.state_abbreviation AND d.data_period = v_period
        JOIN sub_products       AS sp ON sp.sub_product_id = c.sub_product_id
        JOIN products           AS p  ON p.product_id = sp.product_id
        JOIN product_categories AS pc ON pc.category_id = p.category_id
        GROUP BY pc.category_name
    ) AS nat ON nat.category_name = st.category_name
    ORDER BY st.complaint_count DESC;

    -- Result 3: how companies responded to this state's complaints.
    SELECT
        COALESCE(cr.response_name, 'Not recorded') AS company_response_to_consumer,
        COUNT(*) AS complaint_count,
        ROUND(100 * COUNT(*) / v_total, 2) AS pct_of_state_complaints
    FROM complaints AS c
    LEFT JOIN company_responses AS cr ON cr.response_id = c.response_id
    WHERE c.state_abbreviation = v_state
    GROUP BY COALESCE(cr.response_name, 'Not recorded')
    ORDER BY complaint_count DESC;

    -- Result 4: top 5 companies by complaint count.
    SELECT
        co.company_name,
        COUNT(*) AS complaint_count,
        ROUND(100 * COUNT(*) / v_total, 2) AS pct_of_state_complaints
    FROM complaints AS c
    JOIN companies AS co ON co.company_id = c.company_id
    WHERE c.state_abbreviation = v_state
    GROUP BY co.company_name
    ORDER BY complaint_count DESC, co.company_name
    LIMIT 5;
END$$


-- ----------------------------------------------------------------------
-- PROCEDURE sp_compare_category_by_income(p_category)
-- For one product category (e.g. 'Debt collection'), splits the places
-- with Census demographics into 4 groups by median household income
-- (quartile 1 = lowest income) and shows, for each group:
--   * the category's share of all complaints in that group (%)
--   * the category's complaints per 1,000 residents (2020-2024 total)
-- Stops with an error if the category does not exist or if no Census
-- demographics are loaded.
-- Example: CALL sp_compare_category_by_income('Debt collection');
-- ----------------------------------------------------------------------
CREATE PROCEDURE sp_compare_category_by_income(IN p_category VARCHAR(150))
COMMENT 'Share and rate of one product category in each median-income quartile'
BEGIN
    DECLARE v_category_id INT;
    DECLARE v_period      VARCHAR(40);
    DECLARE v_msg         VARCHAR(128);

    -- Input check 1: the category must exist (the match ignores upper/lower case).
    SET v_category_id = (SELECT category_id FROM product_categories
                         WHERE category_name = TRIM(p_category));
    IF v_category_id IS NULL THEN
        SET v_msg = CONCAT('Unknown product category: ', LEFT(COALESCE(p_category, 'NULL'), 50),
                           '. See SELECT category_name FROM product_categories.');
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_msg;
    END IF;

    -- Input check 2: quartiles need Census data.
    SET v_period = (SELECT MAX(data_period) FROM state_demographics);
    IF v_period IS NULL THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'No Census demographics loaded: state_demographics is empty.';
    END IF;

    WITH
    -- One row per place with demographics, with its income quartile.
    state_quartiles AS (
        SELECT d.state_abbreviation,
               d.total_population,
               d.median_household_income_usd,
               NTILE(4) OVER (ORDER BY d.median_household_income_usd, d.state_abbreviation)
                   AS income_quartile
        FROM state_demographics AS d
        WHERE d.data_period = v_period
          AND d.median_household_income_usd IS NOT NULL
    ),
    -- Complaint counts per place: all complaints and this category only.
    state_counts AS (
        SELECT c.state_abbreviation,
               COUNT(*) AS all_complaints,
               SUM(p.category_id = v_category_id) AS category_complaints
        FROM complaints AS c
        JOIN sub_products AS sp ON sp.sub_product_id = c.sub_product_id
        JOIN products     AS p  ON p.product_id = sp.product_id
        WHERE c.state_abbreviation IS NOT NULL
        GROUP BY c.state_abbreviation
    )
    SELECT
        q.income_quartile,
        (SELECT category_name FROM product_categories WHERE category_id = v_category_id) AS category_name,
        COUNT(*) AS states_in_quartile,
        MIN(q.median_household_income_usd) AS min_median_income_usd,
        MAX(q.median_household_income_usd) AS max_median_income_usd,
        SUM(COALESCE(sc.category_complaints, 0)) AS category_complaints,
        SUM(COALESCE(sc.all_complaints, 0)) AS all_complaints,
        ROUND(100 * SUM(COALESCE(sc.category_complaints, 0))
                  / NULLIF(SUM(COALESCE(sc.all_complaints, 0)), 0), 2) AS category_pct_of_complaints,
        fn_rate_per_1000(SUM(COALESCE(sc.category_complaints, 0)), SUM(q.total_population))
            AS category_complaints_per_1000_residents
    FROM state_quartiles AS q
    LEFT JOIN state_counts AS sc ON sc.state_abbreviation = q.state_abbreviation
    GROUP BY q.income_quartile
    ORDER BY q.income_quartile;
END$$


-- ----------------------------------------------------------------------
-- PROCEDURE sp_reassign_company_response(p_complaint_id, p_response_name, p_was_timely)
-- Changes how a company responded to one complaint, for example after
-- a company corrects its record. It makes up to two changes:
--   1. sets complaints.response_id to the named response
--      (the trigger trg_complaints_response_audit then writes an audit row)
--   2. if p_was_timely is not NULL, sets complaints.response_was_timely
--      (must be 0 or 1; the table's CHECK rule rejects anything else)
--
-- TRANSACTION: both changes, plus the audit row, happen together or not
-- at all. START TRANSACTION begins the unit of work and COMMIT saves it.
-- If any error happens (unknown complaint, unknown response, or a bad
-- timely value that fails in step 2 after step 1 already ran), the EXIT
-- HANDLER runs ROLLBACK, which undoes step 1 and the audit row, and then
-- RESIGNAL passes the original error message back to the caller.
--
-- Warning: START TRANSACTION implicitly COMMITs any transaction the caller
-- already has open, so do not call this procedure inside your own
-- transaction and expect to roll it back afterwards.
--
-- Examples:
--   CALL sp_reassign_company_response(3500000, 'Closed with monetary relief', NULL);
--   CALL sp_reassign_company_response(3500000, 'Closed with explanation', 1);
-- ----------------------------------------------------------------------
CREATE PROCEDURE sp_reassign_company_response(
    IN p_complaint_id  BIGINT,
    IN p_response_name VARCHAR(100),
    IN p_was_timely    TINYINT
)
COMMENT 'Changes one complaint''s company response inside a transaction (rolls back on any error)'
BEGIN
    DECLARE v_found       INT;
    DECLARE v_old_id      INT;
    DECLARE v_response_id INT;
    DECLARE v_msg         VARCHAR(128);

    -- If anything below fails, undo all of it and report the error.
    DECLARE EXIT HANDLER FOR SQLEXCEPTION
    BEGIN
        ROLLBACK;
        RESIGNAL;
    END;

    START TRANSACTION;

    -- Check the complaint exists. FOR UPDATE locks its row so nobody else
    -- can change it until we COMMIT or ROLLBACK. COUNT(*) always returns
    -- one row, so this never raises a "no data" warning.
    SELECT COUNT(*), MAX(response_id) INTO v_found, v_old_id
    FROM complaints
    WHERE complaint_id = p_complaint_id
    FOR UPDATE;

    IF v_found = 0 THEN
        SET v_msg = CONCAT('Unknown complaint_id: ', COALESCE(p_complaint_id, 'NULL'));
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_msg;
    END IF;

    -- Check the response name exists.
    SET v_response_id = (SELECT response_id FROM company_responses
                         WHERE response_name = TRIM(p_response_name));
    IF v_response_id IS NULL THEN
        SET v_msg = CONCAT('Unknown company response: ', LEFT(COALESCE(p_response_name, 'NULL'), 60),
                           '. See company_responses.');
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_msg;
    END IF;

    -- Step 1: change the response (the trigger logs it).
    UPDATE complaints
    SET response_id = v_response_id
    WHERE complaint_id = p_complaint_id;

    -- Step 2: optionally change the timely flag. A value other than 0 or 1
    -- breaks the CHECK rule chk_complaints_timely, the handler rolls back,
    -- and step 1 is undone too.
    IF p_was_timely IS NOT NULL THEN
        UPDATE complaints
        SET response_was_timely = p_was_timely
        WHERE complaint_id = p_complaint_id;
    END IF;

    COMMIT;

    -- Show the saved result.
    SELECT c.complaint_id,
           old_cr.response_name AS old_response,
           new_cr.response_name AS new_response,
           c.response_was_timely
    FROM complaints AS c
    LEFT JOIN company_responses AS new_cr ON new_cr.response_id = c.response_id
    LEFT JOIN company_responses AS old_cr ON old_cr.response_id = v_old_id
    WHERE c.complaint_id = p_complaint_id;
END$$


-- ----------------------------------------------------------------------
-- PROCEDURE sp_validate_demographics(...)
-- Shared checks for one state_demographics row. Both demographics
-- triggers call it, so the rules are written only once.
-- NULL values are allowed (the Census sometimes has no estimate).
-- The table also has CHECK rules; this procedure adds stricter limits
-- and clearer error messages that name the state.
-- ----------------------------------------------------------------------
CREATE PROCEDURE sp_validate_demographics(
    IN p_state       CHAR(2),
    IN p_population  INT,
    IN p_income      INT,
    IN p_poverty     DECIMAL(5,2),
    IN p_bachelors   DECIMAL(5,2),
    IN p_unemployed  DECIMAL(5,2)
)
COMMENT 'Rejects impossible Census values. Called by the state_demographics triggers'
BEGIN
    DECLARE v_msg VARCHAR(128);

    IF p_population IS NOT NULL AND p_population <= 0 THEN
        SET v_msg = CONCAT('Bad demographics for ', p_state, ': population must be above 0.');
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_msg;
    END IF;

    -- No US state has a median household income below $10,000 or above $500,000.
    IF p_income IS NOT NULL AND (p_income < 10000 OR p_income > 500000) THEN
        SET v_msg = CONCAT('Bad demographics for ', p_state,
                           ': median income must be between 10000 and 500000 USD.');
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_msg;
    END IF;

    IF (p_poverty    IS NOT NULL AND (p_poverty    < 0 OR p_poverty    > 100))
    OR (p_bachelors  IS NOT NULL AND (p_bachelors  < 0 OR p_bachelors  > 100))
    OR (p_unemployed IS NOT NULL AND (p_unemployed < 0 OR p_unemployed > 100)) THEN
        SET v_msg = CONCAT('Bad demographics for ', p_state,
                           ': percentages must be between 0 and 100.');
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_msg;
    END IF;
END$$


-- ----------------------------------------------------------------------
-- TRIGGER trg_complaints_response_audit
-- Runs after every UPDATE on complaints. If response_id changed, it adds
-- one row to complaint_response_audit with the old and new values.
-- The <=> operator is "equal, treating two NULLs as equal", so a change
-- from NULL to a value (or back) is also logged.
-- ----------------------------------------------------------------------
CREATE TRIGGER trg_complaints_response_audit
AFTER UPDATE ON complaints
FOR EACH ROW
BEGIN
    IF NOT (OLD.response_id <=> NEW.response_id) THEN
        INSERT INTO complaint_response_audit
            (complaint_id, old_response_id, new_response_id, changed_by)
        VALUES
            (NEW.complaint_id, OLD.response_id, NEW.response_id, USER());
    END IF;
END$$


-- ----------------------------------------------------------------------
-- TRIGGERS trg_demographics_before_insert / trg_demographics_before_update
-- Run before a row is added to or changed in state_demographics and stop
-- the statement (nothing is saved) if a value is impossible.
-- ----------------------------------------------------------------------
CREATE TRIGGER trg_demographics_before_insert
BEFORE INSERT ON state_demographics
FOR EACH ROW
BEGIN
    CALL sp_validate_demographics(NEW.state_abbreviation, NEW.total_population,
        NEW.median_household_income_usd, NEW.poverty_rate_pct,
        NEW.bachelors_degree_or_higher_pct, NEW.unemployment_rate_pct);
END$$

CREATE TRIGGER trg_demographics_before_update
BEFORE UPDATE ON state_demographics
FOR EACH ROW
BEGIN
    CALL sp_validate_demographics(NEW.state_abbreviation, NEW.total_population,
        NEW.median_household_income_usd, NEW.poverty_rate_pct,
        NEW.bachelors_degree_or_higher_pct, NEW.unemployment_rate_pct);
END$$

DELIMITER ;


-- ----------------------------------------------------------------------
-- EVENT ev_purge_old_response_audit (bonus)
-- Once a day, deletes audit rows older than 2 years so the table does
-- not grow forever. Events only run when the server's event scheduler
-- is on (it is on by default in MySQL 8). Check with:
--   SHOW VARIABLES LIKE 'event_scheduler';
-- A one-statement event needs no BEGIN/END, so no DELIMITER is needed.
-- ----------------------------------------------------------------------
CREATE EVENT ev_purge_old_response_audit
ON SCHEDULE EVERY 1 DAY
STARTS CURRENT_TIMESTAMP + INTERVAL 1 HOUR
COMMENT 'Deletes complaint_response_audit rows older than 2 years'
DO
    DELETE FROM complaint_response_audit
    WHERE changed_at < NOW() - INTERVAL 2 YEAR;


-- ----------------------------------------------------------------------
-- Summary: list what this file created
-- ----------------------------------------------------------------------
SELECT ROUTINE_TYPE AS object_type, ROUTINE_NAME AS object_name
FROM information_schema.ROUTINES
WHERE ROUTINE_SCHEMA = DATABASE()
UNION ALL
SELECT 'TRIGGER', TRIGGER_NAME
FROM information_schema.TRIGGERS
WHERE TRIGGER_SCHEMA = DATABASE()
UNION ALL
SELECT 'EVENT', EVENT_NAME
FROM information_schema.EVENTS
WHERE EVENT_SCHEMA = DATABASE()
ORDER BY object_type, object_name;
