"""
Independently recompute the 15 research queries in pandas and compare them
with the saved outputs/q01.csv ... outputs/q15.csv.

The script does NOT reuse the query SQL or the views. It pulls a few small
aggregate tables straight from the base tables (counts by state, product
category, year, response, channel, tag and company), rebuilds every query
result in pandas, and checks that each value matches the CSV.

Run from the repo root, after scripts/run_queries.py:
    .venv/bin/python scripts/verify_queries.py

The session is READ ONLY. Exit code 1 if any query does not match.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pymysql

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))
import config  # noqa: E402

OUT = REPO_ROOT / "outputs"
TOL = 0.0051  # values are rounded to 2 or 3 decimals in SQL


def connect():
    con = pymysql.connect(host=config.DB_HOST, port=config.DB_PORT, user=config.DB_USER,
                          password=config.DB_PASSWORD, database=config.DB_NAME, charset="utf8mb4")
    with con.cursor() as cur:
        cur.execute("SET SESSION TRANSACTION READ ONLY")
    return con


def read_sql(con, sql):
    with con.cursor() as cur:
        cur.execute(sql)
        cols = [d[0] for d in cur.description]
        df = pd.DataFrame(cur.fetchall(), columns=cols)
    for c in df.columns:  # Decimal -> float
        if df[c].dtype == object:
            try:
                df[c] = pd.to_numeric(df[c])
            except (ValueError, TypeError):
                pass
    return df


def compare(name, expected, actual_csv, keys, cols, tol=TOL, results=None):
    """Compare recomputed columns with the CSV, joined on the key columns."""
    actual = pd.read_csv(OUT / actual_csv)
    problems = []
    if len(expected) != len(actual):
        problems.append(f"row count recomputed {len(expected)} vs csv {len(actual)}")
    m = expected.merge(actual, on=keys, how="outer", suffixes=("_py", "_sql"), indicator=True)
    unmatched = int((m["_merge"] != "both").sum())
    if unmatched:
        problems.append(f"{unmatched} rows do not match on keys {keys}")
    m = m[m["_merge"] == "both"]
    worst = 0.0
    for c in cols:
        a, b = m[f"{c}_py"], m[f"{c}_sql"]
        if pd.api.types.is_numeric_dtype(a) and pd.api.types.is_numeric_dtype(b):
            both_null = a.isna() & b.isna()
            diff = (a.astype(float) - b.astype(float)).abs()
            bad = (~both_null) & ((diff > tol) | (a.isna() != b.isna()))
            worst = max(worst, float(diff[~both_null].max() if (~both_null).any() else 0))
        else:
            # Text column: NULL on both sides counts as a match.
            bad = (a.astype(str) != b.astype(str)) & ~(a.isna() & b.isna())
        if bad.any():
            problems.append(f"{c}: {int(bad.sum())} mismatches, e.g. "
                            f"{m.loc[bad, keys + [f'{c}_py', f'{c}_sql']].head(2).to_dict('records')}")
    status = "PASS" if not problems else "FAIL"
    line = f"{name:<5} {status}  rows={len(actual):>3}  cols checked={len(cols):>2}  max |diff|={worst:.4f}"
    print(line)
    for p in problems:
        print("        " + p)
    results.append((name, status, line, problems))


def quartile(df, col):
    """NTILE(4) over (col, state_abbreviation): 52 places -> 4 groups of 13."""
    order = df.sort_values([col, "state_abbreviation"]).reset_index(drop=True)
    n = len(order)
    # NTILE: the first n % 4 groups get one extra row.
    sizes = [n // 4 + (1 if i < n % 4 else 0) for i in range(4)]
    order["q"] = np.repeat([1, 2, 3, 4], sizes)
    return order.set_index("state_abbreviation")["q"]


def r(x, nd):
    """Round half away from zero, like MySQL ROUND on exact decimals."""
    x = np.asarray(x, dtype=float)
    return np.sign(x) * np.floor(np.abs(x) * 10**nd + 0.5 + 1e-9) / 10**nd


def main():
    con = connect()
    # ---- Aggregates straight from base tables ---------------------------
    demo = read_sql(con, """
        SELECT d.state_abbreviation, s.state_name, s.jurisdiction_type, rg.region_name,
               dv.division_name, d.total_population, d.median_household_income_usd,
               d.poverty_rate_pct, d.bachelors_degree_or_higher_pct, d.unemployment_rate_pct
        FROM state_demographics AS d
        JOIN states AS s ON s.state_abbreviation = d.state_abbreviation
        LEFT JOIN divisions AS dv ON dv.division_id = s.division_id
        LEFT JOIN regions AS rg ON rg.region_id = dv.region_id""")
    scy = read_sql(con, """
        SELECT c.state_abbreviation, pc.category_name, YEAR(c.date_received) AS yr, COUNT(*) AS n
        FROM complaints AS c
        JOIN sub_products AS sp ON sp.sub_product_id = c.sub_product_id
        JOIN products AS p ON p.product_id = sp.product_id
        JOIN product_categories AS pc ON pc.category_id = p.category_id
        GROUP BY c.state_abbreviation, pc.category_name, YEAR(c.date_received)""")
    states = read_sql(con, """
        SELECT s.state_abbreviation, s.state_name, s.jurisdiction_type, rg.region_name, dv.division_name
        FROM states AS s LEFT JOIN divisions AS dv ON dv.division_id = s.division_id
        LEFT JOIN regions AS rg ON rg.region_id = dv.region_id""")
    resp = read_sql(con, """
        SELECT c.state_abbreviation, cr.response_name, pc.category_name, COUNT(*) AS n
        FROM complaints AS c
        LEFT JOIN company_responses AS cr ON cr.response_id = c.response_id
        JOIN sub_products AS sp ON sp.sub_product_id = c.sub_product_id
        JOIN products AS p ON p.product_id = sp.product_id
        JOIN product_categories AS pc ON pc.category_id = p.category_id
        WHERE c.state_abbreviation IS NOT NULL
        GROUP BY c.state_abbreviation, cr.response_name, pc.category_name""")
    timely = read_sql(con, """
        SELECT state_abbreviation, response_was_timely AS t, COUNT(*) AS n FROM complaints
        WHERE state_abbreviation IS NOT NULL GROUP BY state_abbreviation, response_was_timely""")
    chan = read_sql(con, """
        SELECT c.state_abbreviation, ch.channel_name, COUNT(*) AS n FROM complaints AS c
        LEFT JOIN submission_channels AS ch ON ch.channel_id = c.channel_id
        WHERE c.state_abbreviation IS NOT NULL GROUP BY c.state_abbreviation, ch.channel_name""")
    tags = read_sql(con, """
        SELECT c.state_abbreviation, t.tag_name, COUNT(*) AS n FROM complaint_tags AS ct
        JOIN tags AS t ON t.tag_id = ct.tag_id JOIN complaints AS c ON c.complaint_id = ct.complaint_id
        WHERE c.state_abbreviation IS NOT NULL GROUP BY c.state_abbreviation, t.tag_name""")
    comp = read_sql(con, """
        SELECT c.state_abbreviation, co.company_name, COUNT(*) AS n FROM complaints AS c
        JOIN companies AS co ON co.company_id = c.company_id
        JOIN state_demographics AS d ON d.state_abbreviation = c.state_abbreviation
        GROUP BY c.state_abbreviation, co.company_name""")
    con.close()

    places = set(demo.state_abbreviation)
    s52 = scy[scy.state_abbreviation.isin(places)]
    by_state = s52.groupby("state_abbreviation")["n"].sum()
    d = demo.set_index("state_abbreviation").copy()
    d["complaint_count"] = by_state.reindex(d.index).fillna(0).astype(int)
    d["rate"] = 1000 * d.complaint_count / d.total_population
    results = []

    # ---- Q1 ----------------------------------------------------------------
    q1 = d.reset_index()
    q1["complaints_per_1000_residents"] = r(q1.rate, 3)
    # Ranks use the unrounded rate (rounding to 3 decimals would create false ties).
    q1["rate_rank"] = q1.rate.rank(method="min", ascending=False).astype(int)
    nat = r(1000 * q1.complaint_count.sum() / q1.total_population.sum(), 3)
    q1["ratio_to_national_rate"] = r(q1.complaints_per_1000_residents / nat, 2)
    compare("Q1", q1, "q01.csv", ["state_abbreviation"],
            ["rate_rank", "total_population", "complaint_count", "complaints_per_1000_residents",
             "ratio_to_national_rate", "region_name"], results=results)

    # ---- Q2 ----------------------------------------------------------------
    non_cr = s52[s52.category_name != "Credit reporting"].groupby("state_abbreviation")["n"].sum()
    q2 = d.reset_index()
    q2["complaints_excl_credit_reporting"] = q2.state_abbreviation.map(non_cr).fillna(0).astype(int)
    q2["rate_all_per_1000"] = r(q2.rate, 3)
    q2["rate_excl_credit_reporting_per_1000"] = r(1000 * q2.complaints_excl_credit_reporting
                                                   / q2.total_population, 3)
    # Ranks use the unrounded rates (rounding to 3 decimals would create false ties).
    q2["rank_all_complaints"] = q2.rate.rank(method="min", ascending=False).astype(int)
    q2["rank_excl_credit_reporting"] = (q2.complaints_excl_credit_reporting / q2.total_population).rank(
        method="min", ascending=False).astype(int)
    q2["rank_change"] = q2.rank_all_complaints - q2.rank_excl_credit_reporting
    q2["pct_not_credit_reporting"] = r(100 * q2.complaints_excl_credit_reporting / q2.complaint_count, 2)
    compare("Q2", q2, "q02.csv", ["state_abbreviation"],
            ["rank_excl_credit_reporting", "rank_all_complaints", "rank_change",
             "complaints_excl_credit_reporting", "pct_not_credit_reporting",
             "rate_all_per_1000", "rate_excl_credit_reporting_per_1000"], results=results)
    # Ties in the SQL output (should be none: ranks use unrounded rates).
    q2_csv = pd.read_csv(OUT / "q02.csv")
    n_ties = {c: int(q2_csv[c].duplicated().sum())
              for c in ("rank_excl_credit_reporting", "rank_all_complaints")}
    print(f"        note: tied ranks in q02.csv: {n_ties}")

    # ---- Q3 / Q4 / Q5 --------------------------------------------------------
    def quartile_summary(col, qname, measure_names):
        qq = quartile(d.reset_index(), col)
        g = d.assign(q=qq).groupby("q")
        out = pd.DataFrame({
            "states_in_quartile": g.size(),
            measure_names[0]: g[col].min(),
            measure_names[1]: g[col].max(),
            "total_population": g.total_population.sum(),
            "complaint_count": g.complaint_count.sum(),
        })
        out["pooled_complaints_per_1000"] = r(1000 * out.complaint_count / out.total_population, 3)
        out["avg_state_complaints_per_1000"] = r(
            d.assign(q=qq, rr=r(d.rate, 3)).groupby("q").rr.mean(), 3)
        out["states"] = d.assign(q=qq).reset_index().groupby("q").state_abbreviation.apply(
            lambda s: " ".join(sorted(s)))
        return out.reset_index().rename(columns={"q": qname})

    base_cols = ["states_in_quartile", "total_population", "complaint_count",
                 "pooled_complaints_per_1000", "avg_state_complaints_per_1000"]
    q3 = quartile_summary("median_household_income_usd", "income_quartile",
                          ["min_median_income_usd", "max_median_income_usd"])
    compare("Q3", q3, "q03.csv", ["income_quartile"],
            base_cols + ["min_median_income_usd", "max_median_income_usd", "states"], results=results)
    q4 = quartile_summary("bachelors_degree_or_higher_pct", "bachelors_quartile",
                          ["min_bachelors_pct", "max_bachelors_pct"])
    compare("Q4", q4, "q04.csv", ["bachelors_quartile"],
            base_cols + ["min_bachelors_pct", "max_bachelors_pct", "states"], results=results)
    pov = quartile_summary("poverty_rate_pct", "quartile", ["min_measure_pct", "max_measure_pct"])
    pov["quartile_type"] = "Poverty rate"
    une = quartile_summary("unemployment_rate_pct", "quartile", ["min_measure_pct", "max_measure_pct"])
    une["quartile_type"] = "Unemployment rate"
    compare("Q5", pd.concat([pov, une]), "q05.csv", ["quartile_type", "quartile"],
            base_cols + ["min_measure_pct", "max_measure_pct"], results=results)

    # ---- Q6 ----------------------------------------------------------------
    inc_q = quartile(d.reset_index(), "median_household_income_usd")
    q6 = (s52.assign(income_quartile=s52.state_abbreviation.map(inc_q))
              .groupby(["income_quartile", "category_name"]).n.sum().rename("complaint_count").reset_index())
    q6["pct_of_quartile_complaints"] = r(100 * q6.complaint_count
                                         / q6.groupby("income_quartile").complaint_count.transform("sum"), 2)
    q6["category_rank_in_quartile"] = q6.groupby("income_quartile").complaint_count.rank(
        method="min", ascending=False).astype(int)
    compare("Q6", q6, "q06.csv", ["income_quartile", "category_name"],
            ["complaint_count", "pct_of_quartile_complaints", "category_rank_in_quartile"], results=results)

    # ---- Q7 ----------------------------------------------------------------
    pov_q = quartile(d.reset_index(), "poverty_rate_pct")
    t = s52.assign(q=s52.state_abbreviation.map(pov_q))
    g = t.groupby("q")
    q7 = pd.DataFrame({
        "all_complaints": g.n.sum(),
        "debt_collection_complaints": t[t.category_name == "Debt collection"].groupby("q").n.sum(),
        "credit_reporting_complaints": t[t.category_name == "Credit reporting"].groupby("q").n.sum(),
        "min_poverty_pct": d.assign(q=pov_q).groupby("q").poverty_rate_pct.min(),
        "max_poverty_pct": d.assign(q=pov_q).groupby("q").poverty_rate_pct.max(),
        "pop": d.assign(q=pov_q).groupby("q").total_population.sum(),
    })
    q7["debt_collection_pct"] = r(100 * q7.debt_collection_complaints / q7.all_complaints, 2)
    q7["credit_reporting_pct"] = r(100 * q7.credit_reporting_complaints / q7.all_complaints, 2)
    both = q7.debt_collection_complaints + q7.credit_reporting_complaints
    q7["combined_pct"] = r(100 * both / q7.all_complaints, 2)
    q7["combined_per_1000_residents"] = r(1000 * both / q7["pop"], 3)
    q7 = q7.reset_index().rename(columns={"q": "poverty_quartile"})
    compare("Q7", q7, "q07.csv", ["poverty_quartile"],
            ["all_complaints", "debt_collection_complaints", "credit_reporting_complaints",
             "min_poverty_pct", "max_poverty_pct", "debt_collection_pct", "credit_reporting_pct",
             "combined_pct", "combined_per_1000_residents"], results=results)

    # ---- Q8 (location quotient, written the textbook way) ------------------
    sc = s52.groupby(["state_abbreviation", "category_name"]).n.sum().rename("complaint_count").reset_index()
    pop = sc.state_abbreviation.map(d.total_population)
    nat_pop = d.total_population.sum()
    state_share = sc.complaint_count / sc.groupby("state_abbreviation").complaint_count.transform("sum")
    cat_tot = sc.groupby("category_name").complaint_count.sum()
    nat_share = sc.category_name.map(cat_tot / cat_tot.sum())
    sc["state_category_pct"] = r(100 * state_share, 2)
    sc["national_category_pct"] = r(100 * nat_share, 2)
    sc["lq_exact"] = state_share / nat_share
    sc["location_quotient"] = r(sc.lq_exact, 2)
    # Per-resident comparison: state rate for the category vs national rate.
    state_rate = 1000 * sc.complaint_count / pop
    nat_rate = 1000 * sc.category_name.map(cat_tot) / nat_pop
    sc["state_category_per_1000_residents"] = r(state_rate, 3)
    sc["national_category_per_1000_residents"] = r(nat_rate, 3)
    sc["per_resident_ratio"] = r(state_rate / nat_rate, 2)
    q8 = (sc[(sc.lq_exact >= 1.5) & (sc.complaint_count >= 100)]
          .sort_values(["lq_exact", "complaint_count"], ascending=[False, False]).head(25))
    compare("Q8", q8, "q08.csv", ["state_abbreviation", "category_name"],
            ["complaint_count", "state_category_pct", "national_category_pct", "location_quotient",
             "state_category_per_1000_residents", "national_category_per_1000_residents",
             "per_resident_ratio"],
            results=results)
    print(f"        note: {int(((sc.lq_exact >= 1.5) & (sc.complaint_count >= 100)).sum())} state-category "
          f"pairs pass the LQ >= 1.5 and count >= 100 filter; the query shows the top 25")

    # ---- Q9 (two scopes: all complaints, and without credit reporting) -----
    q9_parts = []
    for scope, keep in [("All complaints", lambda x: x),
                        ("Excluding credit reporting", lambda x: x[x.category_name != "Credit reporting"])]:
        rr = keep(resp[resp.state_abbreviation.isin(places)]).copy()
        rr["q"] = rr.state_abbreviation.map(inc_q)
        piv = rr.pivot_table(index="q", columns="response_name", values="n", aggfunc="sum", fill_value=0)
        allc = rr.groupby("q").n.sum()
        mon, non = piv.get("Closed with monetary relief", 0), piv.get("Closed with non-monetary relief", 0)
        exp_, unt = piv.get("Closed with explanation", 0), piv.get("Untimely response", 0)
        part = pd.DataFrame({
            "all_complaints": allc,
            "monetary_relief_pct": r(100 * mon / allc, 2),
            "non_monetary_relief_pct": r(100 * non / allc, 2),
            "any_relief_pct": r(100 * (mon + non) / allc, 2),
            "explanation_pct": r(100 * exp_ / allc, 2),
            "untimely_pct": r(100 * unt / allc, 2),
            "other_or_not_recorded_pct": r(100 * (allc - mon - non - exp_ - unt) / allc, 2),
            "relief_per_100_explanations": r(100 * (mon + non) / exp_, 2),
        }).reset_index().rename(columns={"q": "income_quartile"})
        part.insert(0, "scope", scope)
        q9_parts.append(part)
    q9 = pd.concat(q9_parts, ignore_index=True)
    compare("Q9", q9, "q09.csv", ["scope", "income_quartile"], list(q9.columns[2:]), results=results)

    # ---- Q10 ---------------------------------------------------------------
    tm = timely.merge(states, on="state_abbreviation")
    tm = tm[tm.division_name.notna()]
    tm["flag"] = np.where(tm.t.notna(), tm.n, 0)
    tm["ok"] = np.where(tm.t == 1, tm.n, 0)
    rows = []
    for keys, grp in [*tm.groupby(["region_name", "division_name"]),
                      *[((reg, "All divisions"), g) for reg, g in tm.groupby("region_name")],
                      (("All regions", "All divisions"), tm)]:
        rows.append({"region_name": keys[0], "division_name": keys[1], "complaint_count": grp.n.sum(),
                     "complaints_with_timely_flag": grp.flag.sum(), "timely_complaints": grp.ok.sum(),
                     "timely_response_pct": float(r(100 * grp.ok.sum() / grp.flag.sum(), 2))})
    compare("Q10", pd.DataFrame(rows), "q10.csv", ["region_name", "division_name"],
            ["complaint_count", "complaints_with_timely_flag", "timely_complaints", "timely_response_pct"],
            results=results)

    # ---- Q11 (all complaints, including NULL state and territories) --------
    cy = scy.groupby(["category_name", "yr"]).n.sum()
    full = pd.MultiIndex.from_product([sorted(scy.category_name.unique()), sorted(scy.yr.unique())],
                                      names=["category_name", "complaint_year"])
    q11 = cy.reindex(full, fill_value=0).rename("complaint_count").reset_index()
    q11["pct_of_year_complaints"] = r(100 * q11.complaint_count
                                      / q11.groupby("complaint_year").complaint_count.transform("sum"), 2)
    q11["previous_year_count"] = q11.groupby("category_name").complaint_count.shift(1)
    q11["yoy_pct_change"] = r(100 * (q11.complaint_count - q11.previous_year_count)
                              / q11.previous_year_count.replace(0, np.nan), 2)
    compare("Q11", q11, "q11.csv", ["category_name", "complaint_year"],
            ["complaint_count", "pct_of_year_complaints", "previous_year_count", "yoy_pct_change"],
            results=results)
    print(f"        note: Q11 total over all rows = {q11.complaint_count.sum():,} (should equal all complaints)")

    # ---- Q12 ---------------------------------------------------------------
    cm = comp.sort_values(["state_abbreviation", "n", "company_name"], ascending=[True, False, True])
    top = cm.groupby("state_abbreviation").head(1).copy()
    top["state_complaints"] = top.state_abbreviation.map(comp.groupby("state_abbreviation").n.sum())
    top = top.rename(columns={"company_name": "top_company", "n": "top_company_complaints"})
    top["top_company_pct"] = r(100 * top.top_company_complaints / top.state_complaints, 2)
    top["states_where_company_is_top"] = top.top_company.map(top.top_company.value_counts())
    compare("Q12", top, "q12.csv", ["state_abbreviation"],
            ["top_company", "top_company_complaints", "state_complaints", "top_company_pct",
             "states_where_company_is_top"], results=results)

    # ---- Q13 ---------------------------------------------------------------
    tg = tags.pivot_table(index="state_abbreviation", columns="tag_name", values="n", aggfunc="sum",
                          fill_value=0)
    q13 = d[["complaint_count"]].copy()
    q13["servicemember_complaints"] = tg.get("Servicemember").reindex(q13.index).fillna(0).astype(int)
    q13["older_american_complaints"] = tg.get("Older American").reindex(q13.index).fillna(0).astype(int)
    q13["servicemember_per_1000_complaints"] = r(1000 * q13.servicemember_complaints / q13.complaint_count, 3)
    q13["older_american_per_1000_complaints"] = r(1000 * q13.older_american_complaints / q13.complaint_count, 3)
    # Ranks use the unrounded shares (rounding would create false ties).
    q13["servicemember_rank"] = (q13.servicemember_complaints / q13.complaint_count).rank(
        method="min", ascending=False)
    q13["older_american_rank"] = (q13.older_american_complaints / q13.complaint_count).rank(
        method="min", ascending=False)
    compare("Q13", q13.reset_index(), "q13.csv", ["state_abbreviation"], list(q13.columns), results=results)

    # ---- Q14 ---------------------------------------------------------------
    bq = quartile(d.reset_index(), "bachelors_degree_or_higher_pct")
    cc = chan[chan.state_abbreviation.isin(places)].copy()
    cc["q"] = cc.state_abbreviation.map(bq)
    pv = cc.pivot_table(index="q", columns="channel_name", values="n", aggfunc="sum", fill_value=0)
    allc = cc.groupby("q").n.sum()
    named = ["Web", "Referral", "Phone", "Postal mail"]
    q14 = pd.DataFrame({"all_complaints": allc})
    for ch, col in zip(named, ["web_pct", "referral_pct", "phone_pct", "postal_mail_pct"]):
        q14[col] = r(100 * pv[ch] / allc, 2)
    q14["other_or_unknown_pct"] = r(100 * (allc - pv[named].sum(axis=1)) / allc, 2)
    q14 = q14.reset_index().rename(columns={"q": "bachelors_quartile"})
    compare("Q14", q14, "q14.csv", ["bachelors_quartile"], list(q14.columns[1:]), results=results)

    # ---- Q15 ---------------------------------------------------------------
    sy = s52.groupby(["state_abbreviation", "yr"]).n.sum().unstack()
    q15 = pd.DataFrame({"complaints_2020": sy[2020], "complaints_2021": sy[2021],
                        "complaints_2024": sy[2024]})
    for y in (2021, 2022, 2023, 2024):
        q15[f"yoy_{y}_pct"] = r(100 * (sy[y] - sy[y - 1]) / sy[y - 1], 2)
    q15["total_change_pct"] = r(100 * (sy[2024] - sy[2020]) / sy[2020], 2)
    q15["cagr_pct"] = r(100 * ((sy[2024] / sy[2020]) ** 0.25 - 1), 2)
    q15["cagr_2021_2024_pct"] = r(100 * ((sy[2024] / sy[2021]) ** (1 / 3) - 1), 2)
    compare("Q15", q15.reset_index(), "q15.csv", ["state_abbreviation"], list(q15.columns), results=results)

    n_fail = sum(1 for _, s, _, _ in results if s == "FAIL")
    print(f"\n{len(results)} queries checked, {len(results) - n_fail} PASS, {n_fail} FAIL")
    sys.exit(1 if n_fail else 0)


if __name__ == "__main__":
    main()
