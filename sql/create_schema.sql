-- Create all tables.
-- WARNING: this drops every table first, so all loaded data is deleted.
-- Only run it when you want to rebuild the database from scratch.
--
-- Table groups (15 final tables + 2 staging tables):
--   Geography:   regions, divisions, states
--   Census data: state_demographics
--   Products:    product_categories, products, sub_products
--   Lookups:     issues, companies, submission_channels, company_responses,
--                public_responses, tags
--   Facts:       complaints, complaint_tags
--   Staging:     stg_acs, stg_complaints (raw text from the APIs)
--   (The 16th final table, complaint_response_audit, is created in
--   create_stored_programs.sql next to the trigger that fills it.)
--
-- Every table uses the InnoDB engine (needed for foreign keys) and the
-- utf8mb4 character set (handles any character, including accents).

-- No USE statement on purpose: src/load_db.py connects to the database
-- named by DB_NAME in .env. In MySQL Workbench, select the database first
-- (double-click it in the schema list), then run this file.


-- ----------------------------------------------------------------------
-- Drop old objects
-- ----------------------------------------------------------------------

-- The old analysis views point at columns that no longer exist.
-- create_views.sql creates them again.
DROP VIEW IF EXISTS v_state_complaint_rates;
DROP VIEW IF EXISTS v_state_product_mix;
DROP VIEW IF EXISTS v_state_company_responses;
DROP VIEW IF EXISTS v_complaints_detail;

-- Turning off foreign key checks lets us drop tables in any order.
-- This list covers both the old schema and the new one.
-- complaint_response_audit is created by create_stored_programs.sql (it
-- points at complaints), but it is dropped here too so a rebuild never
-- leaves old audit rows pointing at complaints that no longer exist.
SET FOREIGN_KEY_CHECKS = 0;
DROP TABLE IF EXISTS complaint_response_audit;
DROP TABLE IF EXISTS complaint_tags;
DROP TABLE IF EXISTS complaints;
DROP TABLE IF EXISTS tags;
DROP TABLE IF EXISTS public_responses;
DROP TABLE IF EXISTS company_responses;
DROP TABLE IF EXISTS submission_channels;
DROP TABLE IF EXISTS companies;
DROP TABLE IF EXISTS issues;
DROP TABLE IF EXISTS sub_products;
DROP TABLE IF EXISTS products;
DROP TABLE IF EXISTS product_categories;
DROP TABLE IF EXISTS state_demographics;
DROP TABLE IF EXISTS states;
DROP TABLE IF EXISTS divisions;
DROP TABLE IF EXISTS regions;
DROP TABLE IF EXISTS stg_complaints;
DROP TABLE IF EXISTS stg_acs;
SET FOREIGN_KEY_CHECKS = 1;


-- ----------------------------------------------------------------------
-- Geography: regions -> divisions -> states
-- Region is stored once per division (not once per state), so the
-- states table stays in 3NF.
-- ----------------------------------------------------------------------

CREATE TABLE regions (
    region_id    TINYINT UNSIGNED NOT NULL COMMENT 'Census region code (1 Northeast, 2 Midwest, 3 South, 4 West)',
    region_name  VARCHAR(20)      NOT NULL COMMENT 'Census region name',
    PRIMARY KEY (region_id),
    UNIQUE KEY uq_regions_name (region_name)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
  COMMENT = 'The four Census Bureau regions';

CREATE TABLE divisions (
    division_id    TINYINT UNSIGNED NOT NULL COMMENT 'Census division code (1 to 9)',
    division_name  VARCHAR(30)      NOT NULL COMMENT 'Census division name (e.g. Pacific, New England)',
    region_id      TINYINT UNSIGNED NOT NULL COMMENT 'Region this division belongs to',
    PRIMARY KEY (division_id),
    UNIQUE KEY uq_divisions_name (division_name),
    CONSTRAINT fk_divisions_region FOREIGN KEY (region_id) REFERENCES regions (region_id)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
  COMMENT = 'The nine Census Bureau divisions, each inside one region';

CREATE TABLE states (
    state_abbreviation CHAR(2)      NOT NULL COMMENT 'Two-letter postal code used by the CFPB (e.g. CA, PR, AE)',
    fips_code          CHAR(2)      NULL     COMMENT 'Census FIPS state code (e.g. 06 for California). NULL for military codes',
    state_name         VARCHAR(60)  NOT NULL COMMENT 'Full name of the state, territory or military area',
    jurisdiction_type  VARCHAR(30)  NOT NULL COMMENT 'State, District, Territory, Military or Freely Associated State',
    division_id        TINYINT UNSIGNED NULL COMMENT 'Census division. NULL for places outside the 50 states and DC',
    PRIMARY KEY (state_abbreviation),
    UNIQUE KEY uq_states_fips (fips_code),
    UNIQUE KEY uq_states_name (state_name),
    KEY ix_states_division (division_id),
    CONSTRAINT fk_states_division FOREIGN KEY (division_id) REFERENCES divisions (division_id),
    CONSTRAINT chk_states_type CHECK (jurisdiction_type IN
        ('State', 'District', 'Territory', 'Military', 'Freely Associated State'))
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
  COMMENT = 'Every place code a complaint can have: 50 states, DC, territories, freely associated states and military mail codes';


-- ----------------------------------------------------------------------
-- State demographics from the Census ACS
-- Only the 50 states, DC and Puerto Rico have Census rows.
-- ----------------------------------------------------------------------

CREATE TABLE state_demographics (
    state_abbreviation             CHAR(2)       NOT NULL COMMENT 'State linked to the states table',
    data_period                    VARCHAR(40)   NOT NULL COMMENT 'Years covered by the Census estimates (e.g. 2020-2024 5-year average)',
    total_population               INT           NULL     COMMENT 'Total number of residents',
    median_household_income_usd    INT           NULL     COMMENT 'Median household income in US dollars',
    poverty_rate_pct               DECIMAL(5,2)  NULL     COMMENT 'Percent of residents living below the federal poverty line',
    bachelors_degree_or_higher_pct DECIMAL(5,2)  NULL     COMMENT 'Percent of adults age 25+ with a bachelor''s degree or higher',
    unemployment_rate_pct          DECIMAL(5,2)  NULL     COMMENT 'Percent of the labor force (age 16+) that is unemployed',
    PRIMARY KEY (state_abbreviation, data_period),
    CONSTRAINT fk_demographics_state FOREIGN KEY (state_abbreviation) REFERENCES states (state_abbreviation),
    CONSTRAINT chk_demo_population   CHECK (total_population >= 0),
    CONSTRAINT chk_demo_income       CHECK (median_household_income_usd >= 0),
    CONSTRAINT chk_demo_poverty      CHECK (poverty_rate_pct BETWEEN 0 AND 100),
    CONSTRAINT chk_demo_bachelors    CHECK (bachelors_degree_or_higher_pct BETWEEN 0 AND 100),
    CONSTRAINT chk_demo_unemployment CHECK (unemployment_rate_pct BETWEEN 0 AND 100)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
  COMMENT = 'Census ACS population, income, poverty, education and unemployment by state and data period';


-- ----------------------------------------------------------------------
-- Products: product_categories -> products -> sub_products
-- The CFPB renamed some products during 2020-2024. A category groups the
-- old and new names so trends can be compared across years.
-- ----------------------------------------------------------------------

CREATE TABLE product_categories (
    category_id    INT          NOT NULL AUTO_INCREMENT COMMENT 'Unique category ID',
    category_name  VARCHAR(150) NOT NULL COMMENT 'Stable product group (e.g. Credit reporting)',
    PRIMARY KEY (category_id),
    UNIQUE KEY uq_categories_name (category_name)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
  COMMENT = 'Product groups that combine product names the CFPB renamed';

CREATE TABLE products (
    product_id    INT          NOT NULL AUTO_INCREMENT COMMENT 'Unique product ID',
    product_name  VARCHAR(150) NOT NULL COMMENT 'Product name exactly as the CFPB reports it',
    category_id   INT          NOT NULL COMMENT 'Category this product belongs to',
    PRIMARY KEY (product_id),
    UNIQUE KEY uq_products_name (product_name),
    KEY ix_products_category (category_id),
    CONSTRAINT fk_products_category FOREIGN KEY (category_id) REFERENCES product_categories (category_id)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
  COMMENT = 'Financial products named in complaints (e.g. Mortgage, Debt collection)';

CREATE TABLE sub_products (
    sub_product_id    INT          NOT NULL AUTO_INCREMENT COMMENT 'Unique sub-product ID',
    product_id        INT          NOT NULL COMMENT 'Product this sub-product belongs to',
    sub_product_name  VARCHAR(150) NOT NULL COMMENT 'More specific product type. Not specified if blank',
    PRIMARY KEY (sub_product_id),
    UNIQUE KEY uq_sub_products (product_id, sub_product_name),
    CONSTRAINT fk_sub_products_product FOREIGN KEY (product_id) REFERENCES products (product_id)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
  COMMENT = 'Sub-products within each product. A complaint points here, and the product is found through this table';


-- ----------------------------------------------------------------------
-- Lookup tables for values that repeat in millions of complaints
-- ----------------------------------------------------------------------

CREATE TABLE issues (
    issue_id        INT          NOT NULL AUTO_INCREMENT COMMENT 'Unique issue ID',
    issue_name      VARCHAR(255) NOT NULL COMMENT 'Main issue reported by the consumer. Not specified if blank',
    sub_issue_name  VARCHAR(255) NOT NULL DEFAULT 'Not specified' COMMENT 'More specific issue. Not specified if blank',
    PRIMARY KEY (issue_id),
    UNIQUE KEY uq_issues (issue_name, sub_issue_name)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
  COMMENT = 'Issue and sub-issue pairs reported in complaints';

CREATE TABLE companies (
    company_id    INT          NOT NULL AUTO_INCREMENT COMMENT 'Unique company ID',
    company_name  VARCHAR(255) NOT NULL COMMENT 'Company the complaint was filed against. Not specified if blank',
    PRIMARY KEY (company_id),
    UNIQUE KEY uq_companies_name (company_name)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
  COMMENT = 'Companies named in CFPB complaints';

CREATE TABLE submission_channels (
    channel_id    INT         NOT NULL AUTO_INCREMENT COMMENT 'Unique channel ID',
    channel_name  VARCHAR(50) NOT NULL COMMENT 'How the complaint reached the CFPB (e.g. Web, Phone, Referral)',
    PRIMARY KEY (channel_id),
    UNIQUE KEY uq_channels_name (channel_name)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
  COMMENT = 'Ways a complaint can be submitted to the CFPB';

CREATE TABLE company_responses (
    response_id    INT          NOT NULL AUTO_INCREMENT COMMENT 'Unique response ID',
    response_name  VARCHAR(100) NOT NULL COMMENT 'How the company closed the complaint (e.g. Closed with explanation)',
    PRIMARY KEY (response_id),
    UNIQUE KEY uq_responses_name (response_name)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
  COMMENT = 'Company responses to the consumer';

CREATE TABLE public_responses (
    public_response_id    INT          NOT NULL AUTO_INCREMENT COMMENT 'Unique public response ID',
    public_response_text  VARCHAR(255) NOT NULL COMMENT 'Optional public statement the company chose to publish',
    PRIMARY KEY (public_response_id),
    UNIQUE KEY uq_public_responses_text (public_response_text)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
  COMMENT = 'Standard public statements companies can choose from';

CREATE TABLE tags (
    tag_id    INT         NOT NULL AUTO_INCREMENT COMMENT 'Unique tag ID',
    tag_name  VARCHAR(50) NOT NULL COMMENT 'CFPB label for the consumer (Older American or Servicemember)',
    PRIMARY KEY (tag_id),
    UNIQUE KEY uq_tags_name (tag_name)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
  COMMENT = 'Single tag values. A complaint can have zero, one or several tags';


-- ----------------------------------------------------------------------
-- Complaints and their tags
-- Columns follow the CFPB Consumer Complaint Database field reference.
-- ----------------------------------------------------------------------

CREATE TABLE complaints (
    complaint_id          BIGINT      NOT NULL COMMENT 'Unique CFPB complaint number',
    date_received         DATE        NOT NULL COMMENT 'Date the CFPB received the complaint',
    date_sent_to_company  DATE        NULL     COMMENT 'Date the CFPB sent the complaint to the company',
    sub_product_id        INT         NOT NULL COMMENT 'Sub-product (and through it, the product) of the complaint',
    issue_id              INT         NOT NULL COMMENT 'Issue and sub-issue of the complaint',
    company_id            INT         NOT NULL COMMENT 'Company the complaint was filed against',
    state_abbreviation    CHAR(2)     NULL     COMMENT 'Consumer state, territory or military code. NULL if blank or unknown',
    zip_code              VARCHAR(10) NULL     COMMENT 'Consumer ZIP code, which may have masked digits (e.g. 123XX)',
    channel_id            INT         NULL     COMMENT 'How the complaint was submitted. NULL if blank',
    response_id           INT         NULL     COMMENT 'Company response to the consumer. NULL if not yet given',
    public_response_id    INT         NULL     COMMENT 'Public statement from the company. NULL if none',
    response_was_timely   TINYINT(1)  NULL     COMMENT '1 if the company responded on time, 0 if late, NULL if unknown',
    PRIMARY KEY (complaint_id),
    KEY ix_complaints_date (date_received),
    KEY ix_complaints_state (state_abbreviation),
    KEY ix_complaints_sub_product (sub_product_id),
    KEY ix_complaints_company (company_id),
    KEY ix_complaints_response (response_id),
    KEY ix_complaints_issue (issue_id),
    CONSTRAINT fk_complaints_sub_product     FOREIGN KEY (sub_product_id)     REFERENCES sub_products (sub_product_id),
    CONSTRAINT fk_complaints_issue           FOREIGN KEY (issue_id)           REFERENCES issues (issue_id),
    CONSTRAINT fk_complaints_company         FOREIGN KEY (company_id)         REFERENCES companies (company_id),
    CONSTRAINT fk_complaints_state           FOREIGN KEY (state_abbreviation) REFERENCES states (state_abbreviation),
    CONSTRAINT fk_complaints_channel         FOREIGN KEY (channel_id)         REFERENCES submission_channels (channel_id),
    CONSTRAINT fk_complaints_response        FOREIGN KEY (response_id)        REFERENCES company_responses (response_id),
    CONSTRAINT fk_complaints_public_response FOREIGN KEY (public_response_id) REFERENCES public_responses (public_response_id),
    CONSTRAINT chk_complaints_date CHECK (date_received BETWEEN '2020-01-01' AND '2024-12-31'),
    CONSTRAINT chk_complaints_timely CHECK (response_was_timely IN (0, 1))
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
  COMMENT = 'Consumer complaints received by the CFPB from 2020-01-01 to 2024-12-31';

CREATE TABLE complaint_tags (
    complaint_id  BIGINT NOT NULL COMMENT 'Complaint that has the tag',
    tag_id        INT    NOT NULL COMMENT 'Tag given to the complaint',
    PRIMARY KEY (complaint_id, tag_id),
    KEY ix_complaint_tags_tag (tag_id),
    CONSTRAINT fk_complaint_tags_complaint FOREIGN KEY (complaint_id) REFERENCES complaints (complaint_id),
    CONSTRAINT fk_complaint_tags_tag       FOREIGN KEY (tag_id)       REFERENCES tags (tag_id)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
  COMMENT = 'Links complaints to tags. One row per complaint and tag (replaces the old comma list)';


-- ----------------------------------------------------------------------
-- Staging tables
-- Store the API data as plain text before cleaning and moving it.
-- The column names match the API field names exactly.
-- These tables have no primary key on purpose: they hold raw rows,
-- duplicates included, so the cleaning SQL can count and check them.
-- ----------------------------------------------------------------------

CREATE TABLE stg_acs (
    state          VARCHAR(2)   COMMENT 'Census FIPS state code',
    NAME           VARCHAR(60)  COMMENT 'State name',
    B01003_001E    VARCHAR(20)  COMMENT 'Total population',
    B19013_001E    VARCHAR(20)  COMMENT 'Median household income (USD)',
    B15003_001E    VARCHAR(20)  COMMENT 'Adults 25+ (total)',
    B15003_022E    VARCHAR(20)  COMMENT 'Adults 25+ with bachelor''s degree',
    B15003_023E    VARCHAR(20)  COMMENT 'Adults 25+ with master''s degree',
    B15003_024E    VARCHAR(20)  COMMENT 'Adults 25+ with professional school degree',
    B15003_025E    VARCHAR(20)  COMMENT 'Adults 25+ with doctorate degree',
    S1701_C03_001E VARCHAR(20)  COMMENT 'Percent below poverty line',
    S2301_C04_001E VARCHAR(20)  COMMENT 'Unemployment rate (percent)',
    data_period    VARCHAR(40)  COMMENT 'ACS period label, added by load_acs.py from config.ACS_DATA_PERIOD_LABEL'
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
  COMMENT = 'Census API data before cleaning';

CREATE TABLE stg_complaints (
    complaint_id             VARCHAR(20)  COMMENT 'CFPB complaint number as text',
    date_received            VARCHAR(30)  COMMENT 'Timestamp such as 2020-01-01T00:10:33.000Z',
    date_sent_to_company     VARCHAR(30)  COMMENT 'Timestamp such as 2020-01-01T06:13:52.000Z',
    product                  VARCHAR(150) COMMENT 'Product name',
    sub_product              VARCHAR(150) COMMENT 'Sub-product name, may be blank',
    issue                    VARCHAR(255) COMMENT 'Issue',
    sub_issue                VARCHAR(255) COMMENT 'Sub-issue, may be blank',
    company                  VARCHAR(255) COMMENT 'Company name',
    state                    VARCHAR(50)  COMMENT 'State code, territory name, or blank',
    zip_code                 VARCHAR(10)  COMMENT 'ZIP code, may be masked',
    tags                     VARCHAR(100) COMMENT 'Comma list of tags, may be blank',
    submitted_via            VARCHAR(50)  COMMENT 'Submission channel',
    company_public_response  VARCHAR(255) COMMENT 'Public response text, may be blank',
    company_response         VARCHAR(100) COMMENT 'Company response to the consumer',
    timely                   VARCHAR(10)  COMMENT 'Yes or No'
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
  COMMENT = 'CFPB complaint data before cleaning';
