# Stored procedure demo

Generated 2026-12-06 20:19 by `scripts/run_procedures_demo.py` against `consumer_complaints` on 127.0.0.1:3309 (read-only session).

Rates per 1,000 residents cover all five years 2020-2024. Complaints show who files, not who is harmed.

## CALL sp_state_profile('GA')

4 result set(s), 7.67 s.

### 1. Demographics, complaint rate and rank

| state_abbreviation | state_name | jurisdiction_type | region_name | division_name | data_period | total_population | median_household_income_usd | poverty_rate_pct | bachelors_degree_or_higher_pct | unemployment_rate_pct | complaint_count | complaints_per_1000_residents | rate_rank | places_ranked |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| GA | Georgia | State | South | South Atlantic | 2020-2024 5-year average | 10940407 | 77353 | 13.40 | 34.95 | 5.10 | 429930 | 39.297 | 1 | 52 |

### 2. Product category mix vs national (the 52 places with Census data)

| category_name | complaint_count | pct_of_state_complaints | pct_of_national_complaints |
|---|---|---|---|
| Credit reporting | 361873 | 84.17 | 80.11 |
| Debt collection | 32613 | 7.59 | 7.07 |
| Credit card or prepaid card | 10402 | 2.42 | 4.26 |
| Checking or savings account | 9084 | 2.11 | 3.32 |
| Mortgage | 5912 | 1.38 | 2.04 |
| Vehicle loan or lease | 3653 | 0.85 | 0.86 |
| Money transfer, virtual currency, or money service | 2539 | 0.59 | 1.05 |
| Payday, title, or personal loan | 1906 | 0.44 | 0.53 |
| Student loan | 1764 | 0.41 | 0.72 |
| Debt or credit management | 184 | 0.04 | 0.05 |

### 3. Company response mix

| company_response_to_consumer | complaint_count | pct_of_state_complaints |
|---|---|---|
| Closed with explanation | 250638 | 58.30 |
| Closed with non-monetary relief | 175747 | 40.88 |
| Closed with monetary relief | 3165 | 0.74 |
| Untimely response | 378 | 0.09 |
| Not recorded | 2 | 0.00 |

### 4. Top 5 companies

| company_name | complaint_count | pct_of_state_complaints |
|---|---|---|
| EQUIFAX, INC. | 117371 | 27.30 |
| TRANSUNION INTERMEDIATE HOLDINGS, INC. | 112687 | 26.21 |
| Experian Information Solutions Inc. | 106496 | 24.77 |
| CAPITAL ONE FINANCIAL CORPORATION | 4459 | 1.04 |
| WELLS FARGO & COMPANY | 4011 | 0.93 |

## CALL sp_compare_category_by_income('Debt collection')

1 result set(s), 3.44 s.

### 1. Debt collection share and rate by median-income quartile

| income_quartile | category_name | states_in_quartile | min_median_income_usd | max_median_income_usd | category_complaints | all_complaints | category_pct_of_complaints | category_complaints_per_1000_residents |
|---|---|---|---|---|---|---|---|---|
| 1 | Debt collection | 13 | 26297 | 71389 | 63817 | 826298 | 7.72 | 1.033 |
| 2 | Debt collection | 13 | 71957 | 77353 | 113121 | 1649713 | 6.86 | 1.530 |
| 3 | Debt collection | 13 | 77485 | 89062 | 136613 | 1931573 | 7.07 | 1.278 |
| 4 | Debt collection | 13 | 92788 | 109870 | 92225 | 1330360 | 6.93 | 0.965 |
