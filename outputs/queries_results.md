# Research query results

Generated 2026-12-06 20:19 by `scripts/run_queries.py` from `queries/queries.sql`, run against `consumer_complaints` on 127.0.0.1:3309.

Data: CFPB complaints received 2020-01-01 to 2024-12-31 joined to Census ACS 2020-2024 5-year state estimates. Rates per 1,000 residents cover the full five years (divide by 5 for a yearly rate).

Reminder: complaints show who files, not who is harmed.

| Query | Rows | Seconds | CSV |
|---|---|---|---|
| Q1 | 52 | 0.44 | `outputs/q01.csv` |
| Q2 | 52 | 1.69 | `outputs/q02.csv` |
| Q3 | 4 | 0.40 | `outputs/q03.csv` |
| Q4 | 4 | 0.37 | `outputs/q04.csv` |
| Q5 | 8 | 0.76 | `outputs/q05.csv` |
| Q6 | 40 | 19.76 | `outputs/q06.csv` |
| Q7 | 4 | 19.91 | `outputs/q07.csv` |
| Q8 | 25 | 19.38 | `outputs/q08.csv` |
| Q9 | 8 | 8.71 | `outputs/q09.csv` |
| Q10 | 14 | 3.70 | `outputs/q10.csv` |
| Q11 | 50 | 3.26 | `outputs/q11.csv` |
| Q12 | 52 | 8.94 | `outputs/q12.csv` |
| Q13 | 52 | 0.72 | `outputs/q13.csv` |
| Q14 | 4 | 1.95 | `outputs/q14.csv` |
| Q15 | 52 | 4.07 | `outputs/q15.csv` |

## Q1. Which states file the most complaints per resident?

Rows: 52. Run time: 0.44 s. Full result: `outputs/q01.csv`. Showing the first 15 rows.

| rate_rank | state_abbreviation | state_name | region_name | total_population | complaint_count | complaints_per_1000_residents | ratio_to_national_rate |
|---|---|---|---|---|---|---|---|
| 1 | GA | Georgia | South | 10940407 | 429930 | 39.297 | 2.32 |
| 2 | FL | Florida | South | 22416077 | 771356 | 34.411 | 2.03 |
| 3 | DC | District of Columbia | South | 681294 | 21884 | 32.121 | 1.89 |
| 4 | DE | Delaware | South | 1021191 | 29720 | 29.103 | 1.72 |
| 5 | NV | Nevada | West | 3184612 | 85809 | 26.945 | 1.59 |
| 6 | LA | Louisiana | South | 4611961 | 116882 | 25.343 | 1.49 |
| 7 | MD | Maryland | South | 6206011 | 149025 | 24.013 | 1.42 |
| 8 | TX | Texas | South | 30188424 | 702892 | 23.283 | 1.37 |
| 9 | AL | Alabama | South | 5086768 | 117802 | 23.159 | 1.36 |
| 10 | PA | Pennsylvania | Northeast | 13018639 | 286536 | 22.010 | 1.30 |
| 11 | NJ | New Jersey | Northeast | 9343809 | 199076 | 21.306 | 1.26 |
| 12 | SC | South Carolina | South | 5296225 | 111335 | 21.022 | 1.24 |
| 13 | MS | Mississippi | South | 2946779 | 59637 | 20.238 | 1.19 |
| 14 | IL | Illinois | Midwest | 12694798 | 250127 | 19.703 | 1.16 |
| 15 | NY | New York | Northeast | 19852366 | 370422 | 18.659 | 1.10 |

## Q2. Does the state ranking change when credit reporting is removed?

Rows: 52. Run time: 1.69 s. Full result: `outputs/q02.csv`. Showing the first 15 rows.

| rank_excl_credit_reporting | rank_all_complaints | rank_change | state_abbreviation | state_name | all_complaints | complaints_excl_credit_reporting | pct_not_credit_reporting | rate_all_per_1000 | rate_excl_credit_reporting_per_1000 |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 3 | 2 | DC | District of Columbia | 21884 | 5622 | 25.69 | 32.121 | 8.252 |
| 2 | 1 | -1 | GA | Georgia | 429930 | 68057 | 15.83 | 39.297 | 6.221 |
| 3 | 4 | 1 | DE | Delaware | 29720 | 5929 | 19.95 | 29.103 | 5.806 |
| 4 | 2 | -2 | FL | Florida | 771356 | 115482 | 14.97 | 34.411 | 5.152 |
| 5 | 5 | 0 | NV | Nevada | 85809 | 16050 | 18.70 | 26.945 | 5.040 |
| 6 | 7 | 1 | MD | Maryland | 149025 | 29950 | 20.10 | 24.013 | 4.826 |
| 7 | 11 | 4 | NJ | New Jersey | 199076 | 38903 | 19.54 | 21.306 | 4.164 |
| 8 | 8 | 0 | TX | Texas | 702892 | 121259 | 17.25 | 23.283 | 4.017 |
| 9 | 15 | 6 | NY | New York | 370422 | 74586 | 20.14 | 18.659 | 3.757 |
| 10 | 14 | 4 | IL | Illinois | 250127 | 47640 | 19.05 | 19.703 | 3.753 |
| 11 | 18 | 7 | VA | Virginia | 123553 | 32025 | 25.92 | 14.193 | 3.679 |
| 12 | 12 | 0 | SC | South Carolina | 111335 | 19403 | 17.43 | 21.022 | 3.664 |
| 13 | 17 | 4 | CA | California | 592308 | 140515 | 23.72 | 15.076 | 3.577 |
| 14 | 10 | -4 | PA | Pennsylvania | 286536 | 45817 | 15.99 | 22.010 | 3.519 |
| 15 | 6 | -9 | LA | Louisiana | 116882 | 16055 | 13.74 | 25.343 | 3.481 |

## Q3. Do higher-income states file more or fewer complaints per resident?

Rows: 4. Run time: 0.40 s. Full result: `outputs/q03.csv`.

| income_quartile | states_in_quartile | min_median_income_usd | max_median_income_usd | total_population | complaint_count | pooled_complaints_per_1000 | avg_state_complaints_per_1000 | states |
|---|---|---|---|---|---|---|---|---|
| 1 | 13 | 26297 | 71389 | 61756000 | 826298 | 13.380 | 12.681 | AL AR KY LA MO MS NM OH OK PR SC TN WV |
| 2 | 13 | 71957 | 77353 | 73931491 | 1649713 | 22.314 | 11.348 | FL GA IA IN KS ME MI MT NC ND NE SD WY |
| 3 | 13 | 77485 | 89062 | 106930647 | 1931573 | 18.064 | 14.357 | AZ DE ID IL MN NV NY OR PA RI TX VT WI |
| 4 | 13 | 92788 | 109870 | 95538670 | 1330360 | 13.925 | 12.605 | AK CA CO CT DC HI MA MD NH NJ UT VA WA |

## Q4. Do states with more college graduates file more or fewer complaints per resident?

Rows: 4. Run time: 0.37 s. Full result: `outputs/q04.csv`.

| bachelors_quartile | states_in_quartile | min_bachelors_pct | max_bachelors_pct | total_population | complaint_count | pooled_complaints_per_1000 | avg_state_complaints_per_1000 | states |
|---|---|---|---|---|---|---|---|---|
| 1 | 13 | 24.13 | 31.06 | 49075750 | 679352 | 13.843 | 12.575 | AL AR IN KY LA MS NM NV OK PR TN WV WY |
| 2 | 13 | 31.42 | 34.15 | 106847048 | 2074772 | 19.418 | 11.712 | AK AZ FL IA ID MI MO ND OH SC SD TX WI |
| 3 | 13 | 34.58 | 37.74 | 92622274 | 1620320 | 17.494 | 12.889 | CA DE GA HI KS ME MT NC NE OR PA RI UT |
| 4 | 13 | 37.85 | 64.25 | 89611736 | 1363500 | 15.216 | 13.815 | CO CT DC IL MA MD MN NH NJ NY VA VT WA |

## Q5. Do states with more poverty, or more unemployment, file more complaints per resident?

Rows: 8. Run time: 0.76 s. Full result: `outputs/q05.csv`.

| quartile_type | quartile | states_in_quartile | min_measure_pct | max_measure_pct | total_population | complaint_count | pooled_complaints_per_1000 | avg_state_complaints_per_1000 |
|---|---|---|---|---|---|---|---|---|
| Poverty rate | 1 | 13 | 7.20 | 10.10 | 61956550 | 752395 | 12.144 | 9.670 |
| Poverty rate | 2 | 13 | 10.40 | 11.80 | 47693904 | 677411 | 14.203 | 9.339 |
| Poverty rate | 3 | 13 | 11.90 | 13.80 | 141096760 | 2682239 | 19.010 | 16.361 |
| Poverty rate | 4 | 13 | 13.80 | 40.50 | 87409594 | 1625899 | 18.601 | 15.623 |
| Unemployment rate | 1 | 13 | 2.80 | 3.90 | 26199208 | 129139 | 4.929 | 4.316 |
| Unemployment rate | 2 | 13 | 4.00 | 4.90 | 99489066 | 1713316 | 17.221 | 13.250 |
| Unemployment rate | 3 | 13 | 4.90 | 5.60 | 102595715 | 2021882 | 19.707 | 16.583 |
| Unemployment rate | 4 | 13 | 5.70 | 10.70 | 109872819 | 1873607 | 17.053 | 16.843 |

## Q6. Do lower-income and higher-income states complain about different kinds of financial products?

Rows: 40. Run time: 19.76 s. Full result: `outputs/q06.csv`. Showing the first 15 rows.

| income_quartile | category_name | complaint_count | pct_of_quartile_complaints | category_rank_in_quartile |
|---|---|---|---|---|
| 1 | Credit reporting | 668870 | 80.95 | 1 |
| 1 | Debt collection | 63817 | 7.72 | 2 |
| 1 | Credit card or prepaid card | 29027 | 3.51 | 3 |
| 1 | Checking or savings account | 22465 | 2.72 | 4 |
| 1 | Mortgage | 14540 | 1.76 | 5 |
| 1 | Vehicle loan or lease | 7960 | 0.96 | 6 |
| 1 | Money transfer, virtual currency, or money service | 7311 | 0.88 | 7 |
| 1 | Payday, title, or personal loan | 5905 | 0.71 | 8 |
| 1 | Student loan | 5883 | 0.71 | 9 |
| 1 | Debt or credit management | 520 | 0.06 | 10 |
| 2 | Credit reporting | 1369929 | 83.04 | 1 |
| 2 | Debt collection | 113121 | 6.86 | 2 |
| 2 | Credit card or prepaid card | 52843 | 3.20 | 3 |
| 2 | Checking or savings account | 42289 | 2.56 | 4 |
| 2 | Mortgage | 28143 | 1.71 | 5 |

## Q7. Are debt collection and credit reporting complaints a bigger part of the mix in higher-poverty states?

Rows: 4. Run time: 19.91 s. Full result: `outputs/q07.csv`.

| poverty_quartile | min_poverty_pct | max_poverty_pct | all_complaints | debt_collection_complaints | credit_reporting_complaints | debt_collection_pct | credit_reporting_pct | combined_pct | combined_per_1000_residents |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 7.20 | 10.10 | 752395 | 54667 | 556952 | 7.27 | 74.02 | 81.29 | 9.872 |
| 2 | 10.40 | 11.80 | 677411 | 44566 | 541829 | 6.58 | 79.99 | 86.56 | 12.295 |
| 3 | 11.90 | 13.80 | 2682239 | 188229 | 2163824 | 7.02 | 80.67 | 87.69 | 16.670 |
| 4 | 13.80 | 40.50 | 1625899 | 118314 | 1333883 | 7.28 | 82.04 | 89.32 | 16.614 |

## Q8. Which product categories make up a much larger share of a state's complaints than of the nation's complaints, and do those states also file more of that category per resident?

Rows: 25. Run time: 19.38 s. Full result: `outputs/q08.csv`. Showing the first 15 rows.

| state_abbreviation | state_name | category_name | complaint_count | state_category_pct | national_category_pct | location_quotient | state_category_per_1000_residents | national_category_per_1000_residents | per_resident_ratio |
|---|---|---|---|---|---|---|---|---|---|
| ME | Maine | Student loan | 196 | 4.06 | 0.72 | 5.64 | 0.141 | 0.122 | 1.16 |
| VT | Vermont | Mortgage | 224 | 11.26 | 2.04 | 5.51 | 0.346 | 0.347 | 1.0 |
| NH | New Hampshire | Student loan | 229 | 3.47 | 0.72 | 4.81 | 0.164 | 0.122 | 1.34 |
| OR | Oregon | Student loan | 687 | 3.42 | 0.72 | 4.75 | 0.161 | 0.122 | 1.32 |
| WY | Wyoming | Money transfer, virtual currency, or money service | 104 | 4.61 | 1.05 | 4.40 | 0.179 | 0.178 | 1.01 |
| MT | Montana | Student loan | 104 | 3.00 | 0.72 | 4.17 | 0.093 | 0.122 | 0.76 |
| VT | Vermont | Credit card or prepaid card | 349 | 17.55 | 4.26 | 4.12 | 0.539 | 0.723 | 0.75 |
| MT | Montana | Money transfer, virtual currency, or money service | 133 | 3.84 | 1.05 | 3.67 | 0.119 | 0.178 | 0.67 |
| OR | Oregon | Money transfer, virtual currency, or money service | 735 | 3.66 | 1.05 | 3.50 | 0.173 | 0.178 | 0.97 |
| ME | Maine | Mortgage | 340 | 7.04 | 2.04 | 3.45 | 0.245 | 0.347 | 0.71 |
| WV | West Virginia | Student loan | 177 | 2.43 | 0.72 | 3.37 | 0.100 | 0.122 | 0.81 |
| MT | Montana | Mortgage | 237 | 6.84 | 2.04 | 3.35 | 0.212 | 0.347 | 0.61 |
| NH | New Hampshire | Mortgage | 441 | 6.68 | 2.04 | 3.27 | 0.316 | 0.347 | 0.91 |
| VT | Vermont | Checking or savings account | 209 | 10.51 | 3.32 | 3.17 | 0.323 | 0.563 | 0.57 |
| OR | Oregon | Mortgage | 1274 | 6.34 | 2.04 | 3.11 | 0.299 | 0.347 | 0.86 |

## Q9. Do complaints from higher-income states end in relief (money back or a fix) more often than complaints from lower-income states?

Rows: 8. Run time: 8.71 s. Full result: `outputs/q09.csv`.

| scope | income_quartile | all_complaints | monetary_relief_pct | non_monetary_relief_pct | any_relief_pct | explanation_pct | untimely_pct | other_or_not_recorded_pct | relief_per_100_explanations |
|---|---|---|---|---|---|---|---|---|---|
| All complaints | 1 | 826298 | 1.15 | 38.37 | 39.52 | 60.39 | 0.09 | 0.00 | 65.44 |
| All complaints | 2 | 1649713 | 1.09 | 40.75 | 41.84 | 58.08 | 0.07 | 0.00 | 72.04 |
| All complaints | 3 | 1931573 | 1.46 | 39.67 | 41.13 | 58.81 | 0.07 | 0.00 | 69.93 |
| All complaints | 4 | 1330360 | 2.34 | 36.49 | 38.83 | 61.08 | 0.08 | 0.00 | 63.57 |
| Excluding credit reporting | 1 | 157428 | 5.78 | 12.09 | 17.87 | 81.79 | 0.33 | 0.00 | 21.85 |
| Excluding credit reporting | 2 | 279784 | 6.16 | 12.66 | 18.82 | 80.88 | 0.30 | 0.00 | 23.27 |
| Excluding credit reporting | 3 | 375422 | 7.24 | 14.27 | 21.50 | 78.25 | 0.24 | 0.00 | 27.48 |
| Excluding credit reporting | 4 | 328822 | 9.16 | 10.88 | 20.04 | 79.70 | 0.25 | 0.00 | 25.15 |

## Q10. Do companies answer complaints on time equally often in every part of the country?

Rows: 14. Run time: 3.70 s. Full result: `outputs/q10.csv`.

| region_name | division_name | complaint_count | complaints_with_timely_flag | timely_complaints | timely_response_pct |
|---|---|---|---|---|---|
| Midwest | East North Central | 622408 | 622408 | 619434 | 99.52 |
| Midwest | West North Central | 146667 | 146667 | 145607 | 99.28 |
| Midwest | All divisions | 769075 | 769075 | 765041 | 99.48 |
| Northeast | Middle Atlantic | 856034 | 856034 | 852646 | 99.60 |
| Northeast | New England | 145503 | 145503 | 144460 | 99.28 |
| Northeast | All divisions | 1001537 | 1001537 | 997106 | 99.56 |
| South | East South Central | 302038 | 302038 | 300442 | 99.47 |
| South | South Atlantic | 1831846 | 1831846 | 1823269 | 99.53 |
| South | West South Central | 882456 | 882456 | 878673 | 99.57 |
| South | All divisions | 3016340 | 3016340 | 3002384 | 99.54 |
| West | Mountain | 261809 | 261809 | 260016 | 99.32 |
| West | Pacific | 670688 | 670688 | 666338 | 99.35 |
| West | All divisions | 932497 | 932497 | 926354 | 99.34 |
| All regions | All divisions | 5719449 | 5719449 | 5690885 | 99.50 |

## Q11. How did complaints about each product category change from year to year, 2020-2024?

Rows: 50. Run time: 3.26 s. Full result: `outputs/q11.csv`. Showing the first 15 rows.

| category_name | complaint_year | complaint_count | pct_of_year_complaints | previous_year_count | yoy_pct_change |
|---|---|---|---|---|---|
| Checking or savings account | 2020 | 24238 | 5.46 |  |  |
| Checking or savings account | 2021 | 29556 | 5.96 | 24238 | 21.94 |
| Checking or savings account | 2022 | 37582 | 4.70 | 29556 | 27.16 |
| Checking or savings account | 2023 | 49873 | 3.86 | 37582 | 32.70 |
| Checking or savings account | 2024 | 52821 | 1.93 | 49873 | 5.91 |
| Credit card or prepaid card | 2020 | 33879 | 7.63 |  |  |
| Credit card or prepaid card | 2021 | 31822 | 6.42 | 33879 | -6.07 |
| Credit card or prepaid card | 2022 | 39879 | 4.98 | 31822 | 25.32 |
| Credit card or prepaid card | 2023 | 59444 | 4.60 | 39879 | 49.06 |
| Credit card or prepaid card | 2024 | 82312 | 3.01 | 59444 | 38.47 |
| Credit reporting | 2020 | 283715 | 63.87 |  |  |
| Credit reporting | 2021 | 307538 | 62.01 | 283715 | 8.40 |
| Credit reporting | 2022 | 604181 | 75.50 | 307538 | 96.46 |
| Credit reporting | 2023 | 1046866 | 81.02 | 604181 | 73.27 |
| Credit reporting | 2024 | 2365584 | 86.52 | 1046866 | 125.97 |

## Q12. Which company receives the most complaints in each state?

Rows: 52. Run time: 8.94 s. Full result: `outputs/q12.csv`. Showing the first 15 rows.

| state_abbreviation | state_name | top_company | top_company_complaints | state_complaints | top_company_pct | states_where_company_is_top |
|---|---|---|---|---|---|---|
| AK | Alaska | Experian Information Solutions Inc. | 691 | 3467 | 19.93 | 2 |
| AL | Alabama | EQUIFAX, INC. | 35605 | 117802 | 30.22 | 30 |
| AR | Arkansas | TRANSUNION INTERMEDIATE HOLDINGS, INC. | 9586 | 36222 | 26.46 | 20 |
| AZ | Arizona | TRANSUNION INTERMEDIATE HOLDINGS, INC. | 21911 | 92510 | 23.69 | 20 |
| CA | California | TRANSUNION INTERMEDIATE HOLDINGS, INC. | 146061 | 592308 | 24.66 | 20 |
| CO | Colorado | EQUIFAX, INC. | 7343 | 40485 | 18.14 | 30 |
| CT | Connecticut | TRANSUNION INTERMEDIATE HOLDINGS, INC. | 10264 | 44646 | 22.99 | 20 |
| DC | District of Columbia | EQUIFAX, INC. | 5155 | 21884 | 23.56 | 30 |
| DE | Delaware | EQUIFAX, INC. | 7797 | 29720 | 26.23 | 30 |
| FL | Florida | TRANSUNION INTERMEDIATE HOLDINGS, INC. | 212806 | 771356 | 27.59 | 20 |
| GA | Georgia | EQUIFAX, INC. | 117371 | 429930 | 27.30 | 30 |
| HI | Hawaii | TRANSUNION INTERMEDIATE HOLDINGS, INC. | 2058 | 9241 | 22.27 | 20 |
| IA | Iowa | EQUIFAX, INC. | 2837 | 13527 | 20.97 | 30 |
| ID | Idaho | TRANSUNION INTERMEDIATE HOLDINGS, INC. | 1273 | 6960 | 18.29 | 20 |
| IL | Illinois | TRANSUNION INTERMEDIATE HOLDINGS, INC. | 67203 | 250127 | 26.87 | 20 |

## Q13. In which states do servicemembers and older Americans make up the largest part of the complaints?

Rows: 52. Run time: 0.72 s. Full result: `outputs/q13.csv`. Showing the first 15 rows.

| state_abbreviation | state_name | complaint_count | servicemember_complaints | older_american_complaints | servicemember_per_1000_complaints | older_american_per_1000_complaints | servicemember_rank | older_american_rank |
|---|---|---|---|---|---|---|---|---|
| AK | Alaska | 3467 | 612 | 207 | 176.521 | 59.706 | 1 | 6 |
| WY | Wyoming | 2258 | 394 | 131 | 174.491 | 58.016 | 2 | 7 |
| HI | Hawaii | 9241 | 1582 | 369 | 171.194 | 39.931 | 3 | 15 |
| MT | Montana | 3465 | 471 | 239 | 135.931 | 68.975 | 4 | 4 |
| NM | New Mexico | 11702 | 1239 | 773 | 105.879 | 66.057 | 5 | 5 |
| ME | Maine | 4828 | 505 | 378 | 104.598 | 78.293 | 6 | 2 |
| VT | Vermont | 1989 | 202 | 214 | 101.559 | 107.592 | 7 | 1 |
| SD | South Dakota | 2473 | 251 | 125 | 101.496 | 50.546 | 8 | 10 |
| OK | Oklahoma | 26460 | 2445 | 788 | 92.404 | 29.781 | 9 | 26 |
| VA | Virginia | 123553 | 11385 | 3726 | 92.147 | 30.157 | 10 | 25 |
| CO | Colorado | 40485 | 3728 | 1869 | 92.083 | 46.165 | 11 | 12 |
| ID | Idaho | 6960 | 635 | 387 | 91.236 | 55.603 | 12 | 9 |
| WA | Washington | 45588 | 3858 | 1981 | 84.628 | 43.454 | 13 | 14 |
| KY | Kentucky | 24875 | 2105 | 785 | 84.623 | 31.558 | 14 | 22 |
| OR | Oregon | 20084 | 1614 | 1429 | 80.362 | 71.151 | 15 | 3 |

## Q14. Do complaints from more-educated states arrive through different channels (web, referral, phone, mail)?

Rows: 4. Run time: 1.95 s. Full result: `outputs/q14.csv`.

| bachelors_quartile | all_complaints | web_pct | referral_pct | phone_pct | postal_mail_pct | other_or_unknown_pct |
|---|---|---|---|---|---|---|
| 1 | 679352 | 96.96 | 0.95 | 1.61 | 0.38 | 0.10 |
| 2 | 2074772 | 96.89 | 0.89 | 1.50 | 0.64 | 0.08 |
| 3 | 1620320 | 96.57 | 1.27 | 1.73 | 0.36 | 0.07 |
| 4 | 1363500 | 95.82 | 1.70 | 1.97 | 0.38 | 0.13 |

## Q15. How fast did complaints grow in each state from 2020 to 2024?

Rows: 52. Run time: 4.07 s. Full result: `outputs/q15.csv`. Showing the first 15 rows.

| state_abbreviation | state_name | complaints_2020 | complaints_2021 | complaints_2024 | yoy_2021_pct | yoy_2022_pct | yoy_2023_pct | yoy_2024_pct | total_change_pct | cagr_pct | cagr_2021_2024_pct |
|---|---|---|---|---|---|---|---|---|---|---|---|
| IN | Indiana | 3691 | 4285 | 38121 | 16.09 | 98.90 | 106.21 | 116.90 | 932.81 | 79.27 | 107.21 |
| PR | Puerto Rico | 1233 | 1492 | 11892 | 21.01 | 16.62 | 22.87 | 456.22 | 864.48 | 76.23 | 99.75 |
| MS | Mississippi | 3354 | 4633 | 29599 | 38.13 | 89.68 | 50.92 | 123.17 | 782.50 | 72.36 | 85.55 |
| NE | Nebraska | 670 | 737 | 5786 | 10.00 | 63.91 | 189.65 | 65.36 | 763.58 | 71.43 | 98.75 |
| IL | Illinois | 14598 | 18168 | 123674 | 24.46 | 86.20 | 76.94 | 106.61 | 747.20 | 70.61 | 89.52 |
| MI | Michigan | 7740 | 10065 | 63659 | 30.04 | 95.59 | 57.85 | 104.86 | 722.47 | 69.35 | 84.93 |
| LA | Louisiana | 7074 | 11298 | 56673 | 59.71 | 32.73 | 78.99 | 111.14 | 701.15 | 68.24 | 71.18 |
| ND | North Dakota | 221 | 242 | 1711 | 9.50 | 100.83 | 60.70 | 119.08 | 674.21 | 66.81 | 91.93 |
| GA | Georgia | 26854 | 34568 | 205174 | 28.73 | 86.40 | 53.49 | 107.46 | 664.04 | 66.26 | 81.06 |
| MD | Maryland | 9656 | 14037 | 71131 | 45.37 | 56.99 | 45.97 | 121.14 | 636.65 | 64.75 | 71.76 |
| TX | Texas | 49319 | 53300 | 359424 | 8.07 | 62.80 | 77.57 | 133.27 | 628.77 | 64.3 | 88.93 |
| RI | Rhode Island | 810 | 1042 | 5896 | 28.64 | 57.10 | 33.66 | 169.47 | 627.90 | 64.25 | 78.2 |
| NJ | New Jersey | 14223 | 17067 | 101136 | 20.00 | 46.92 | 65.80 | 143.26 | 611.07 | 63.3 | 80.96 |
| SC | South Carolina | 7508 | 10405 | 52155 | 38.59 | 56.11 | 54.06 | 108.42 | 594.66 | 62.35 | 71.14 |
| NC | North Carolina | 12503 | 14686 | 85606 | 17.46 | 100.42 | 54.67 | 88.05 | 584.68 | 61.76 | 79.97 |
