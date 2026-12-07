-- Fill the geography tables: regions, divisions and states.
--
-- Regions and divisions use the official Census Bureau codes as their IDs.
-- The states table holds every place code a CFPB complaint can have:
--   * 50 states and DC (with a Census division)
--   * Puerto Rico and other territories (no division)
--   * Freely associated states (Marshall Islands, Micronesia, Palau)
--   * Military mail codes AA, AE, AP (no FIPS code, no division)
-- Only the 50 states, DC and Puerto Rico get Census demographics, so the
-- other places are kept for complaints but left out of per-capita stats.
--
-- Safe to run more than once: "ON DUPLICATE KEY UPDATE" updates a row
-- that already exists instead of failing on the duplicate key.

-- No USE statement on purpose: src/load_db.py connects to the database
-- named by DB_NAME in .env. In MySQL Workbench, select the database first
-- (double-click it in the schema list), then run this file.


-- ----------------------------------------------------------------------
-- Regions (Census region codes 1 to 4)
-- ----------------------------------------------------------------------
INSERT INTO regions (region_id, region_name) VALUES
(1, 'Northeast'),
(2, 'Midwest'),
(3, 'South'),
(4, 'West')
AS new_row
ON DUPLICATE KEY UPDATE region_name = new_row.region_name;


-- ----------------------------------------------------------------------
-- Divisions (Census division codes 1 to 9) and the region each is in
-- ----------------------------------------------------------------------
INSERT INTO divisions (division_id, division_name, region_id) VALUES
(1, 'New England',        1),
(2, 'Middle Atlantic',    1),
(3, 'East North Central', 2),
(4, 'West North Central', 2),
(5, 'South Atlantic',     3),
(6, 'East South Central', 3),
(7, 'West South Central', 3),
(8, 'Mountain',           4),
(9, 'Pacific',            4)
AS new_row
ON DUPLICATE KEY UPDATE division_name = new_row.division_name,
                        region_id     = new_row.region_id;


-- ----------------------------------------------------------------------
-- States, territories and military codes
-- Columns: postal code, FIPS code, name, type, division ID
-- ----------------------------------------------------------------------
INSERT INTO states (state_abbreviation, fips_code, state_name, jurisdiction_type, division_id) VALUES
-- Northeast: New England (1)
('CT', '09', 'Connecticut',          'State', 1),
('ME', '23', 'Maine',                'State', 1),
('MA', '25', 'Massachusetts',        'State', 1),
('NH', '33', 'New Hampshire',        'State', 1),
('RI', '44', 'Rhode Island',         'State', 1),
('VT', '50', 'Vermont',              'State', 1),
-- Northeast: Middle Atlantic (2)
('NJ', '34', 'New Jersey',           'State', 2),
('NY', '36', 'New York',             'State', 2),
('PA', '42', 'Pennsylvania',         'State', 2),

-- Midwest: East North Central (3)
('IL', '17', 'Illinois',             'State', 3),
('IN', '18', 'Indiana',              'State', 3),
('MI', '26', 'Michigan',             'State', 3),
('OH', '39', 'Ohio',                 'State', 3),
('WI', '55', 'Wisconsin',            'State', 3),
-- Midwest: West North Central (4)
('IA', '19', 'Iowa',                 'State', 4),
('KS', '20', 'Kansas',               'State', 4),
('MN', '27', 'Minnesota',            'State', 4),
('MO', '29', 'Missouri',             'State', 4),
('NE', '31', 'Nebraska',             'State', 4),
('ND', '38', 'North Dakota',         'State', 4),
('SD', '46', 'South Dakota',         'State', 4),

-- South: South Atlantic (5)
('DE', '10', 'Delaware',             'State',    5),
('DC', '11', 'District of Columbia', 'District', 5),
('FL', '12', 'Florida',              'State',    5),
('GA', '13', 'Georgia',              'State',    5),
('MD', '24', 'Maryland',             'State',    5),
('NC', '37', 'North Carolina',       'State',    5),
('SC', '45', 'South Carolina',       'State',    5),
('VA', '51', 'Virginia',             'State',    5),
('WV', '54', 'West Virginia',        'State',    5),
-- South: East South Central (6)
('AL', '01', 'Alabama',              'State', 6),
('KY', '21', 'Kentucky',             'State', 6),
('MS', '28', 'Mississippi',          'State', 6),
('TN', '47', 'Tennessee',            'State', 6),
-- South: West South Central (7)
('AR', '05', 'Arkansas',             'State', 7),
('LA', '22', 'Louisiana',            'State', 7),
('OK', '40', 'Oklahoma',             'State', 7),
('TX', '48', 'Texas',                'State', 7),

-- West: Mountain (8)
('AZ', '04', 'Arizona',              'State', 8),
('CO', '08', 'Colorado',             'State', 8),
('ID', '16', 'Idaho',                'State', 8),
('MT', '30', 'Montana',              'State', 8),
('NV', '32', 'Nevada',               'State', 8),
('NM', '35', 'New Mexico',           'State', 8),
('UT', '49', 'Utah',                 'State', 8),
('WY', '56', 'Wyoming',              'State', 8),
-- West: Pacific (9)
('AK', '02', 'Alaska',               'State', 9),
('CA', '06', 'California',           'State', 9),
('HI', '15', 'Hawaii',               'State', 9),
('OR', '41', 'Oregon',               'State', 9),
('WA', '53', 'Washington',           'State', 9),

-- Territories (no Census division)
('PR', '72', 'Puerto Rico',                          'Territory', NULL),
('VI', '78', 'U.S. Virgin Islands',                  'Territory', NULL),
('GU', '66', 'Guam',                                 'Territory', NULL),
('AS', '60', 'American Samoa',                       'Territory', NULL),
('MP', '69', 'Northern Mariana Islands',             'Territory', NULL),
('UM', '74', 'United States Minor Outlying Islands', 'Territory', NULL),

-- Freely associated states (independent countries that use US mail codes)
('MH', '68', 'Marshall Islands',                     'Freely Associated State', NULL),
('FM', '64', 'Federated States of Micronesia',       'Freely Associated State', NULL),
('PW', '70', 'Palau',                                'Freely Associated State', NULL),

-- Military mail codes (no FIPS code)
('AA', NULL, 'Armed Forces Americas',                'Military', NULL),
('AE', NULL, 'Armed Forces Europe',                  'Military', NULL),
('AP', NULL, 'Armed Forces Pacific',                 'Military', NULL)
AS new_row
ON DUPLICATE KEY UPDATE fips_code         = new_row.fips_code,
                        state_name        = new_row.state_name,
                        jurisdiction_type = new_row.jurisdiction_type,
                        division_id       = new_row.division_id;


-- Check the counts: expect 4 regions, 9 divisions and 63 states rows
-- (50 State, 1 District, 6 Territory, 3 Freely Associated State, 3 Military).
SELECT
    (SELECT COUNT(*) FROM regions)   AS region_rows,
    (SELECT COUNT(*) FROM divisions) AS division_rows,
    (SELECT COUNT(*) FROM states)    AS state_rows;

SELECT jurisdiction_type, COUNT(*) AS state_rows
FROM states
GROUP BY jurisdiction_type
ORDER BY jurisdiction_type;
