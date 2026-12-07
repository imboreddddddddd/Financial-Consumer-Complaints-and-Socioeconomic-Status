# Project Overview: Financial Consumer Complaints and Socioeconomic Status

**CS3200 Database Design, Group TODO (group number)**

**Group members:** Rachel Thomas, Shengjun (Mason) Sun, Kevin [LAST NAME]

> TODO (Mason): fill in the group number and Kevin's last name, list members alphabetically by last name, and export this page as `project_group#_overview.pdf`.

## What the database is designed to do

The database joins two public data sources in MySQL 8:

- **CFPB Consumer Complaint Database.** Every complaint the Consumer Financial Protection Bureau received from January 1, 2020 to December 31, 2024: 5,766,690 complaints about credit reports, debt collection, bank accounts, credit cards, mortgages, student loans and other financial products. Each record has the product, issue, company, the consumer's state, how it was submitted, and how the company responded.
- **Census American Community Survey (ACS) 2020-2024 5-year estimates.** Population, median household income, poverty rate, bachelor's-degree share and unemployment rate for the 50 states, DC and Puerto Rico.

The database stores the complaints once, in a clean and normalized form, and links each one to its state's Census measures. Analysts can then compare complaint rates and complaint types across places with different economic conditions without re-downloading or re-cleaning the data.

The design has 16 tables in third normal form:

- **Geography:** regions, divisions, states, state demographics
- **Products:** product categories, products, sub-products
- **Lookups:** issues, companies, submission channels, company responses, public responses, tags
- **Facts:** complaints, and a complaint-to-tag junction table
- **Audit:** a history of changes to company responses

It also includes four analysis views, a rate function, four stored procedures (one of them a transaction with rollback), three triggers and a daily clean-up event. Two backtests (60 of 60 and 118 of 118 checks passed) confirm that every downloaded complaint reached the final tables.

## Why it is interesting

The CFPB complaint database is one of the largest public records of everyday financial problems in the United States, but it says almost nothing about who files. By adding Census data we can ask whether complaints come mainly from places under economic strain, or from places with more education and awareness of the CFPB. The answer matters for how regulators read complaint counts. A place with few complaints may have few problems, or it may have people who do not know where to complain.

One caveat runs through the project: **complaints show who files, not who is harmed.**

## Questions the database supports

1. Do lower-income states file more or fewer complaints per 1,000 residents?
2. Does the mix of complaint types (for example credit reporting or debt collection) change with income, poverty, unemployment and education?
3. Do complaint rates follow education, which could stand in for awareness?
4. Are there states where one type of complaint shows up much more often than nationally?
5. Do companies respond differently (monetary relief versus an explanation only) depending on state income?

The project answers these with 15 documented SQL queries. They cover state rankings with and without credit reporting, income, education, poverty and unemployment quartiles, product mix, location quotients, company response mix, timeliness by Census region, yearly trends, top companies, servicemember and older-American complaints, submission channels, and growth by state.

## Entity-relationship diagram

![ER diagram](model.png)

> TODO (Mason): export the ER diagram from MySQL Workbench as `docs/model.png` (and `model.pdf`) so it appears here.
