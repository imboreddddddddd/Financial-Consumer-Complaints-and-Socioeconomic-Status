"""
Phase 10 figures for "Financial Consumer Complaints and Socioeconomic Status".

Run from the repo root:
    .venv/bin/python src/figures.py

What it does:
  * Reads the analysis views (v_state_complaint_rates, v_state_product_mix,
    v_state_company_responses) by name. The one figure the views cannot
    feed (annual counts by category) uses a small GROUP BY query, so the
    5.7 million complaint rows never come into pandas.
  * Only runs SELECT statements. It never writes to the database.
  * Saves each chart as a 300 dpi PNG in figures/ and the numbers behind it
    as figures/data/<figure>.csv, so every number on a chart can be traced.

The 52 places: the 50 states, DC and Puerto Rico (the only places with
Census demographics). Quartiles copy queries/queries.sql: sort the 52
places by a Census measure (ties broken by state code) and cut them into
4 groups of 13, like NTILE(4). Quartile 1 is the LOWEST value.

Reminder: complaints show who FILES, not who is harmed.
"""
from __future__ import annotations

import sys
import textwrap
from functools import lru_cache
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # draw to files only, no window

import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker as mticker  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy import stats  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

# Make "import config" work whether this file is run directly or imported
# from the notebook.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402

# ----------------------------------------------------------------------
# Paths and shared style
# ----------------------------------------------------------------------
FIG_DIR = config.PROJECT_ROOT / "figures"
DATA_OUT_DIR = FIG_DIR / "data"
DPI = 300

SOURCE_NOTE = "Source: CFPB Consumer Complaint Database; Census ACS 2020-2024 5-year"
CREDIT = "Credit reporting"

# Colorblind-safe categorical palette (validated with the dataviz skill's
# validator: adjacent pairs pass the CVD and normal-vision checks).
# Colors follow the thing they stand for, so a category keeps its color
# in every figure.
BLUE, ORANGE, AQUA, YELLOW, MAGENTA = "#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac"
GRAY = "#8c8c8c"
TEXT = "#191919"
TEXT_2 = "#5c5c5c"
GRID = "#e3e3e3"

# Product category groups used in figures 5 and 7 (the 5 smallest
# categories are folded into "Other" so no chart needs more than 6 colors).
CATEGORY_COLORS = {
    "Credit reporting": BLUE,
    "Debt collection": ORANGE,
    "Credit card or prepaid card": AQUA,
    "Checking or savings account": YELLOW,
    "Mortgage": MAGENTA,
    "Other (5 smaller categories)": GRAY,
}
MAIN_CATEGORIES = list(CATEGORY_COLORS)[:-1]
OTHER_LABEL = "Other (5 smaller categories)"

RESPONSE_COLORS = {
    "Closed with explanation": BLUE,
    "Closed with non-monetary relief": ORANGE,
    "Closed with monetary relief": AQUA,
    "Untimely, in progress, or not recorded": YELLOW,
}

# Sequential blue ramp (light = low, dark = high) for the maps.
BLUE_RAMP = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 16,
    "axes.titlesize": 20,
    "axes.labelsize": 17,
    "xtick.labelsize": 15,
    "ytick.labelsize": 15,
    "legend.fontsize": 14,
    "axes.edgecolor": "#9c9c9c",
    "axes.linewidth": 0.8,
    "axes.labelcolor": TEXT,
    "xtick.color": TEXT_2,
    "ytick.color": TEXT_2,
    "text.color": TEXT,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.grid": True,
    "grid.color": GRID,
    "grid.linewidth": 0.8,
    "axes.axisbelow": True,
    "savefig.dpi": DPI,
})


# ----------------------------------------------------------------------
# Data loading (read-only SELECTs, cached so each query runs once)
# ----------------------------------------------------------------------
@lru_cache(maxsize=1)
def get_engine():
    """SQLAlchemy engine for the database named in .env."""
    return create_engine(config.database_url())


def _read(sql: str) -> pd.DataFrame:
    with get_engine().connect() as conn:
        return pd.read_sql(text(sql), conn)


@lru_cache(maxsize=1)
def load_state_rates() -> pd.DataFrame:
    """v_state_complaint_rates for the newest Census period (52 rows)."""
    df = _read("""
        SELECT *
        FROM v_state_complaint_rates
        WHERE data_period = (SELECT MAX(data_period) FROM state_demographics)
    """)
    return df.sort_values("state_abbreviation").reset_index(drop=True)


@lru_cache(maxsize=1)
def load_state_categories() -> pd.DataFrame:
    """Complaints per state and product category, from v_state_product_mix."""
    df = _read("""
        SELECT state_abbreviation, category_name, SUM(complaint_count) AS complaint_count
        FROM v_state_product_mix
        WHERE data_period = (SELECT MAX(data_period) FROM state_demographics)
        GROUP BY state_abbreviation, category_name
    """)
    df["complaint_count"] = df["complaint_count"].astype("int64")
    return df


@lru_cache(maxsize=1)
def load_state_responses() -> pd.DataFrame:
    """Complaints per state and company response, from v_state_company_responses."""
    df = _read("""
        SELECT state_abbreviation, company_response_to_consumer, complaint_count
        FROM v_state_company_responses
    """)
    df["complaint_count"] = df["complaint_count"].astype("int64")
    return df


@lru_cache(maxsize=1)
def load_annual_categories() -> pd.DataFrame:
    """Complaints per product category and year (same logic as Q11).

    No view has the year, so this is a small aggregate query: it returns
    about 50 rows, not the 5.7 million complaints. It counts every
    complaint, including those with no state or outside the 52 places.
    """
    df = _read("""
        SELECT pc.category_name, YEAR(c.date_received) AS complaint_year,
               COUNT(*) AS complaint_count
        FROM complaints AS c
        JOIN sub_products       AS sp ON sp.sub_product_id = c.sub_product_id
        JOIN products           AS p  ON p.product_id = sp.product_id
        JOIN product_categories AS pc ON pc.category_id = p.category_id
        GROUP BY pc.category_name, YEAR(c.date_received)
    """)
    df["complaint_count"] = df["complaint_count"].astype("int64")
    return df


# ----------------------------------------------------------------------
# Small helpers
# ----------------------------------------------------------------------
def _ensure_dirs() -> None:
    FIG_DIR.mkdir(exist_ok=True)
    DATA_OUT_DIR.mkdir(exist_ok=True)


def _save_data(df: pd.DataFrame, name: str) -> Path:
    path = DATA_OUT_DIR / f"{name}.csv"
    df.to_csv(path, index=False)
    return path


def ntile(values: pd.Series, keys: pd.Series, n: int = 4) -> pd.Series:
    """Copy of MySQL NTILE(n) OVER (ORDER BY values, keys).

    Sorts by the value, breaks ties by the key (state code), then cuts the
    rows into n groups. If the rows do not split evenly, the first groups
    get one extra row, exactly like NTILE.
    """
    order = pd.DataFrame({"v": values, "k": keys}).sort_values(["v", "k"]).index
    groups = np.array_split(np.arange(len(order)), n)
    result = pd.Series(0, index=values.index, dtype=int)
    for g, positions in enumerate(groups, start=1):
        result.loc[order[positions]] = g
    return result


def income_quartiles() -> pd.DataFrame:
    """The 52 places with their median-income quartile (1 = lowest income)."""
    rates = load_state_rates()
    q = rates[["state_abbreviation", "state_name", "median_household_income_usd"]].copy()
    q["income_quartile"] = ntile(q["median_household_income_usd"], q["state_abbreviation"])
    return q.sort_values(["income_quartile", "median_household_income_usd"]).reset_index(drop=True)


def _quartile_labels(q: pd.DataFrame) -> dict[int, str]:
    """Tick labels such as 'Q1 lowest income\\n$26k to $70k'."""
    names = {1: "Q1 lowest income", 2: "Q2", 3: "Q3", 4: "Q4 highest income"}
    out = {}
    for k, g in q.groupby("income_quartile"):
        lo, hi = g["median_household_income_usd"].min(), g["median_household_income_usd"].max()
        # "\\$" stops matplotlib from reading two $ signs as a math formula
        out[k] = f"{names[k]}\n\\${lo / 1000:.0f}k to \\${hi / 1000:.0f}k"
    return out


def ex_credit_rates() -> pd.DataFrame:
    """Complaints per 1,000 residents without the Credit reporting category."""
    rates = load_state_rates()
    cats = load_state_categories()
    ex = (cats[cats["category_name"] != CREDIT]
          .groupby("state_abbreviation")["complaint_count"].sum()
          .rename("complaints_ex_credit"))
    df = rates.merge(ex, on="state_abbreviation", how="left")
    df["complaints_ex_credit"] = df["complaints_ex_credit"].fillna(0).astype("int64")
    df["complaints_per_1000_ex_credit"] = (1000 * df["complaints_ex_credit"] / df["total_population"]).round(3)
    return df


def _titles(fig, title: str, subtitle: str | None = None, width: int = 62,
            gap_in: float = 0.35) -> None:
    """Finding-style title (bold) and a plain subtitle at the top left.

    Positions are worked out in inches, so they do not depend on the figure
    height. The plot area then starts gap_in inches below the subtitle
    (use a bigger gap when panels have their own titles above them).
    """
    height_in = fig.get_figheight()
    wrapped = textwrap.fill(title, width)
    n_lines = wrapped.count("\n") + 1
    top = 1 - 0.15 / height_in
    fig.text(0.012, top, wrapped, ha="left", va="top", fontsize=23, fontweight="bold", color=TEXT)
    y = top - n_lines * (23 * 1.25 / 72) / height_in - 0.12 / height_in
    if subtitle:
        fig.text(0.012, y, subtitle, ha="left", va="top", fontsize=16, color=TEXT_2)
        y -= (16 * 1.25 / 72) / height_in
    fig.subplots_adjust(top=y - gap_in / height_in)


def _source(fig, extra: str | None = None) -> None:
    note = SOURCE_NOTE if not extra else f"{textwrap.fill(extra, 150)}\n{SOURCE_NOTE}"
    fig.text(0.012, 0.012, note, ha="left", va="bottom", fontsize=12, color=TEXT_2)


def _savefig(fig, name: str) -> Path:
    path = FIG_DIR / f"{name}.png"
    fig.savefig(path, dpi=DPI, facecolor="white")
    plt.close(fig)
    return path


def _fmt_p(p: float) -> str:
    return "p < 0.001" if p < 0.001 else f"p = {p:.3f}"


# ----------------------------------------------------------------------
# Maps (plotly + kaleido, with a matplotlib tile-grid fallback)
# ----------------------------------------------------------------------
# Label positions (longitude, latitude) for the larger states. Small
# states (DE, MD, NJ, RI, CT, MA, NH, VT, DC) are not labeled on the map
# because the text would not fit; their values are in the note or CSV.
LABEL_LONLAT = {
    "GA": (-83.4, 32.6), "FL": (-81.6, 28.3), "NV": (-116.9, 39.3), "TX": (-99.0, 31.3),
    "LA": (-92.4, 31.0), "AL": (-86.8, 32.7), "PA": (-77.6, 40.9), "SC": (-80.9, 33.9),
    "MS": (-89.7, 32.7), "IL": (-89.2, 40.0), "NY": (-75.3, 42.9), "NC": (-79.2, 35.5),
    "CA": (-119.6, 37.2), "VA": (-78.6, 37.6), "TN": (-86.3, 35.8), "MI": (-84.7, 43.6),
    "AZ": (-111.7, 34.3), "OH": (-82.8, 40.3),
}

# Tile-grid positions (column, row) for the fallback map.
TILE_GRID = {
    "AK": (0, 0), "ME": (11, 0),
    "VT": (10, 1), "NH": (11, 1),
    "WA": (1, 2), "ID": (2, 2), "MT": (3, 2), "ND": (4, 2), "MN": (5, 2), "WI": (6, 2),
    "MI": (8, 2), "NY": (9, 2), "MA": (10, 2), "RI": (11, 2),
    "OR": (1, 3), "NV": (2, 3), "WY": (3, 3), "SD": (4, 3), "IA": (5, 3), "IL": (6, 3),
    "IN": (7, 3), "OH": (8, 3), "PA": (9, 3), "NJ": (10, 3), "CT": (11, 3),
    "CA": (1, 4), "UT": (2, 4), "CO": (3, 4), "NE": (4, 4), "MO": (5, 4), "KY": (6, 4),
    "WV": (7, 4), "VA": (8, 4), "MD": (9, 4), "DE": (10, 4),
    "AZ": (2, 5), "NM": (3, 5), "KS": (4, 5), "AR": (5, 5), "TN": (6, 5), "NC": (7, 5),
    "SC": (8, 5), "DC": (9, 5),
    "OK": (4, 6), "LA": (5, 6), "MS": (6, 6), "AL": (7, 6), "GA": (8, 6),
    "HI": (0, 7), "TX": (4, 7), "FL": (9, 7), "PR": (11, 7),
}


def _map_plotly(df: pd.DataFrame, value_col: str, title: str, subtitle: str,
                colorbar_title: str, note: str, out: Path) -> None:
    import plotly.graph_objects as go
    from PIL import Image

    states = df[df["state_abbreviation"] != "PR"]  # PR is outside the USA-states map
    n = len(BLUE_RAMP)
    scale = [[i / (n - 1), c] for i, c in enumerate(BLUE_RAMP)]
    fig = go.Figure(go.Choropleth(
        locations=states["state_abbreviation"], z=states[value_col], locationmode="USA-states",
        colorscale=scale, zmin=0, marker_line_color="white", marker_line_width=1.2,
        colorbar=dict(title=dict(text=colorbar_title, font=dict(size=20)), tickfont=dict(size=19),
                      thickness=26, len=0.78, x=0.985, y=0.47, outlinewidth=0),
    ))
    # Label the 5 highest-rate states that are big enough to hold the text
    # (white text sits on the darkest blues).
    top = states[states["state_abbreviation"].isin(LABEL_LONLAT)].nlargest(5, value_col)
    fig.add_trace(go.Scattergeo(
        lon=[LABEL_LONLAT[a][0] for a in top["state_abbreviation"]],
        lat=[LABEL_LONLAT[a][1] for a in top["state_abbreviation"]], mode="text",
        text=[f"<b>{a}</b><br>{v:.1f}" for a, v in zip(top["state_abbreviation"], top[value_col])],
        textfont=dict(size=17, color="white"), hoverinfo="skip", showlegend=False,
    ))
    fig.update_layout(
        width=1500, height=980, margin=dict(l=20, r=40, t=150, b=170),
        paper_bgcolor="white", font=dict(family="DejaVu Sans, Arial", color=TEXT),
        title=dict(text=f"<b>{title}</b>", x=0.012, xanchor="left", y=0.975, yanchor="top",
                   font=dict(size=30),
                   subtitle=dict(text=subtitle, font=dict(size=21, color=TEXT_2))),
        geo=dict(scope="usa", projection_type="albers usa", projection_scale=1.0,
                 showlakes=False, bgcolor="white",
                 domain=dict(x=[0, 0.9], y=[0, 1])),
        annotations=[
            dict(text=note, x=0.01, y=-0.02, xref="paper", yref="paper", xanchor="left",
                 yanchor="top", showarrow=False, align="left", font=dict(size=18, color=TEXT)),
            dict(text=SOURCE_NOTE, x=0.01, y=-0.15, xref="paper", yref="paper", xanchor="left",
                 yanchor="top", showarrow=False, font=dict(size=16, color=TEXT_2)),
        ],
    )
    # 1500 x 980 at scale 2 gives a 3000 x 1960 px image = 10 x 6.5 in at 300 dpi.
    fig.write_image(str(out), scale=2)
    with Image.open(out) as im:  # stamp 300 dpi into the PNG metadata
        im.save(out, dpi=(DPI, DPI))


def _map_tiles(df: pd.DataFrame, value_col: str, title: str, subtitle: str,
               colorbar_title: str, note: str, out: Path) -> None:
    """Fallback map: one square per state on a grid (used only if kaleido fails)."""
    from matplotlib.colors import LinearSegmentedColormap, Normalize

    cmap = LinearSegmentedColormap.from_list("blues", BLUE_RAMP)
    norm = Normalize(0, df[value_col].max())
    fig, ax = plt.subplots(figsize=(13, 9))
    fig.subplots_adjust(left=0.02, right=0.88, top=0.84, bottom=0.08)
    for _, r in df.iterrows():
        col, row = TILE_GRID[r["state_abbreviation"]]
        v = r[value_col]
        ax.add_patch(plt.Rectangle((col, -row), 0.94, 0.94, color=cmap(norm(v))))
        ink = "white" if norm(v) > 0.45 else TEXT
        ax.text(col + 0.47, -row + 0.6, r["state_abbreviation"], ha="center", va="center",
                fontsize=15, fontweight="bold", color=ink)
        ax.text(col + 0.47, -row + 0.28, f"{v:.1f}", ha="center", va="center", fontsize=12, color=ink)
    ax.set_xlim(-0.1, 12.1)
    ax.set_ylim(-7.2, 1.1)
    ax.set_aspect("equal")
    ax.axis("off")
    cax = fig.add_axes([0.9, 0.2, 0.02, 0.55])
    cb = fig.colorbar(plt.cm.ScalarMappable(norm=norm, cmap=cmap), cax=cax)
    cb.set_label(colorbar_title.replace("<br>", " "))
    cb.outline.set_visible(False)
    _titles(fig, title, subtitle)
    _source(fig, note.replace("<br>", " "))
    fig.savefig(out, dpi=DPI, facecolor="white")
    plt.close(fig)


def _make_map(df, value_col, title, subtitle, colorbar_title, note, name) -> tuple[Path, str]:
    out = FIG_DIR / f"{name}.png"
    try:
        _map_plotly(df, value_col, title, subtitle, colorbar_title, note, out)
        return out, "plotly"
    except Exception as exc:  # kaleido needs Chrome; fall back to matplotlib
        print(f"  plotly/kaleido export failed ({exc!r}); using the matplotlib tile-grid map")
        _map_tiles(df, value_col, title, subtitle, colorbar_title, note, out)
        return out, "tile-grid fallback"


def fig01_map_rate():
    """US map: complaints per 1,000 residents, 2020-2024 total."""
    _ensure_dirs()
    df = load_state_rates()[["state_name", "state_abbreviation", "total_population",
                             "complaint_count", "complaints_per_1000_residents"]]
    df = df.sort_values("complaints_per_1000_residents", ascending=False).reset_index(drop=True)
    _save_data(df, "fig01_map_rate")
    top2 = df["state_name"].iloc[:3].tolist()
    top2 = [s for s in top2 if s != "District of Columbia"][:2]
    title = f"{top2[0]} and {top2[1]} file the most CFPB complaints per resident"
    subtitle = "Complaints per 1,000 residents, all complaints received 2020-2024 (5-year total)"
    dc = df.loc[df.state_abbreviation == "DC", "complaints_per_1000_residents"].iloc[0]
    pr = df.loc[df.state_abbreviation == "PR", "complaints_per_1000_residents"].iloc[0]
    lo = df.iloc[-1]
    note = (f"Too small or off the map: DC {dc:.1f}, Puerto Rico {pr:.1f}.<br>"
            f"Lowest: {lo.state_name} {lo.complaints_per_1000_residents:.1f}. "
            "Divide by 5 for a yearly rate.")
    path, how = _make_map(df, "complaints_per_1000_residents", title, subtitle,
                          "Complaints<br>per 1,000", note, "fig01_map_rate")
    return path, df, how


def fig02_map_rate_ex_credit():
    """Same map, without the Credit reporting category."""
    _ensure_dirs()
    df = ex_credit_rates()[["state_name", "state_abbreviation", "total_population",
                            "complaints_ex_credit", "complaints_per_1000_ex_credit"]]
    df = df.sort_values("complaints_per_1000_ex_credit", ascending=False).reset_index(drop=True)
    _save_data(df, "fig02_map_rate_ex_credit")
    title = "Without credit reporting, DC leads and the South Atlantic still files the most"
    subtitle = ("Complaints per 1,000 residents excluding the Credit reporting category, "
                "2020-2024 (5-year total)")
    dc = df.loc[df.state_abbreviation == "DC", "complaints_per_1000_ex_credit"].iloc[0]
    pr = df.loc[df.state_abbreviation == "PR", "complaints_per_1000_ex_credit"].iloc[0]
    lo = df[df.state_abbreviation != "PR"].iloc[-1]
    note = (f"Too small or off the map: DC {dc:.1f} (highest of all), Puerto Rico {pr:.1f}.<br>"
            f"Lowest state: {lo.state_name} {lo.complaints_per_1000_ex_credit:.1f}. "
            "Divide by 5 for a yearly rate.")
    path, how = _make_map(df, "complaints_per_1000_ex_credit", title, subtitle,
                          "Complaints<br>per 1,000", note, "fig02_map_rate_ex_credit")
    return path, df, how


# ----------------------------------------------------------------------
# Scatterplots
# ----------------------------------------------------------------------
def _place_labels(ax, xs, ys, labels, fontsize=12, iterations=300, obstacles=()):
    """Put a label next to each point and nudge labels apart so they do
    not overlap each other or the points. Labels that end up far from
    their point get a thin leader line. obstacles: extra display-space
    boxes (such as the legend) that labels must stay out of. (A small
    stand-in for adjustText, which is not installed.)"""
    fig = ax.figure
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    to_pts = 72.0 / fig.dpi
    offsets = np.tile([5.0, 3.0], (len(xs), 1))  # starting offset in points
    texts = [ax.annotate(lab, (x, y), xytext=tuple(o), textcoords="offset points",
                         fontsize=fontsize, color=TEXT, va="bottom", ha="left", zorder=5)
             for lab, x, y, o in zip(labels, xs, ys, offsets)]
    pts_disp = ax.transData.transform(np.column_stack([xs, ys]))
    marker_r = 6.0 / to_pts  # marker radius in pixels, roughly
    axbox = ax.get_window_extent(renderer)

    for _ in range(iterations):
        boxes = [t.get_window_extent(renderer).expanded(1.08, 1.15) for t in texts]
        moved = False
        for i, bi in enumerate(boxes):
            push = np.zeros(2)
            for j, bj in enumerate(boxes):
                if i == j or not bi.overlaps(bj):
                    continue
                dx = min(bi.x1, bj.x1) - max(bi.x0, bj.x0)
                dy = min(bi.y1, bj.y1) - max(bi.y0, bj.y0)
                ci = np.array([(bi.x0 + bi.x1) / 2, (bi.y0 + bi.y1) / 2])
                cj = np.array([(bj.x0 + bj.x1) / 2, (bj.y0 + bj.y1) / 2])
                d = ci - cj
                if dy <= dx:  # cheaper to separate vertically
                    push[1] += (dy / 2 + 0.5) * (1 if d[1] >= 0 else -1)
                else:
                    push[0] += (dx / 2 + 0.5) * (1 if d[0] >= 0 else -1)
            for p in pts_disp:  # keep labels off the points
                if (bi.x0 - marker_r < p[0] < bi.x1 + marker_r and
                        bi.y0 - marker_r < p[1] < bi.y1 + marker_r):
                    ci = np.array([(bi.x0 + bi.x1) / 2, (bi.y0 + bi.y1) / 2])
                    d = ci - p
                    push += 1.5 * d / (np.linalg.norm(d) + 1e-6)
            for ob in obstacles:  # keep labels out of the legend
                if bi.overlaps(ob):
                    dy_up, dy_down = ob.y1 - bi.y0, bi.y1 - ob.y0
                    push[1] += (dy_up + 1) if dy_up < dy_down else -(dy_down + 1)
            # stay inside the plot area
            if bi.x1 > axbox.x1:
                push[0] -= bi.x1 - axbox.x1
            if bi.x0 < axbox.x0:
                push[0] += axbox.x0 - bi.x0
            if bi.y1 > axbox.y1:
                push[1] -= bi.y1 - axbox.y1
            if bi.y0 < axbox.y0:
                push[1] += axbox.y0 - bi.y0
            if np.any(np.abs(push) > 0.05):
                offsets[i] += push * to_pts
                texts[i].xyann = tuple(offsets[i])
                moved = True
        if not moved:
            break

    # Leader lines for labels pushed well away from their point.
    for t, o, x, y in zip(texts, offsets, xs, ys):
        if np.hypot(*(o - np.array([5.0, 3.0]))) > 9:
            box = t.get_window_extent(renderer)
            cx, cy = (box.x0 + box.x1) / 2, (box.y0 + box.y1) / 2
            tx, ty = ax.transData.inverted().transform((cx, cy))
            ax.plot([x, tx], [y, ty], color="#b5b5b5", lw=0.7, zorder=1)
    return texts


def _scatter(df: pd.DataFrame, x: str, y: str, xlabel: str, ylabel: str, subtitle: str,
             name: str, xfmt=None, measure: str = "", rate_label: str = "complaint rates",
             legend_loc: str = "upper left"):
    """Rate vs one Census measure for the 52 places, with labels and an OLS line."""
    _ensure_dirs()
    d = df[["state_name", "state_abbreviation", x, y]].copy().reset_index(drop=True)

    # OLS trend and Pearson r on all 52 places; r also shown without PR.
    fit = stats.linregress(d[x], d[y])
    no_pr = d[d.state_abbreviation != "PR"]
    r51, p51 = stats.pearsonr(no_pr[x], no_pr[y])
    d["trend_fitted"] = (fit.intercept + fit.slope * d[x]).round(3)
    d["residual"] = (d[y] - d["trend_fitted"]).round(3)
    sd = d["residual"].std(ddof=1)
    d["std_residual"] = (d["residual"] / sd).round(3)
    d["outlier_over_2sd"] = d["std_residual"].abs() > 2
    _save_data(d, name)

    stats_row = {
        "figure": name, "x": x, "y": y, "n": len(d), "pearson_r": round(fit.rvalue, 4),
        "p_value": fit.pvalue, "slope": fit.slope, "intercept": fit.intercept,
        "n_without_pr": len(no_pr), "pearson_r_without_pr": round(r51, 4), "p_value_without_pr": p51,
        "outliers_over_2sd": ", ".join(d.loc[d.outlier_over_2sd, "state_abbreviation"]),
    }

    # Finding-style title chosen from the result.
    if fit.pvalue >= 0.05:
        title = f"No clear link between {measure} and {rate_label}"
    else:
        direction = "more" if fit.slope > 0 else "fewer"
        title = f"States with higher {measure} file {direction} complaints per resident"
        if rate_label != "complaint rates":
            title += " outside credit reporting"
    outliers = d[d.outlier_over_2sd]

    fig, ax = plt.subplots(figsize=(13, 9))
    fig.subplots_adjust(left=0.1, right=0.97, top=0.85, bottom=0.14)
    normal = d[(d.state_abbreviation != "PR") & ~d.outlier_over_2sd]
    ax.scatter(normal[x], normal[y], s=90, color=BLUE, edgecolor="white", linewidth=1.5,
               zorder=3, label="State or DC")
    if len(outliers):
        o = outliers[outliers.state_abbreviation != "PR"]
        ax.scatter(o[x], o[y], s=110, color=ORANGE, edgecolor="white", linewidth=1.5, zorder=4,
                   label=f"Outlier, more than 2 SD from the line ({', '.join(o.state_abbreviation)})")
    pr = d[d.state_abbreviation == "PR"]
    ax.scatter(pr[x], pr[y], s=90, facecolor="white", edgecolor=BLUE, linewidth=2, zorder=4,
               label="Puerto Rico (hollow; included in the line)")
    xs = np.linspace(d[x].min(), d[x].max(), 100)
    ax.plot(xs, fit.intercept + fit.slope * xs, color=TEXT, lw=2, zorder=2,
            label=f"OLS trend, 52 places: r = {fit.rvalue:.2f}, {_fmt_p(fit.pvalue)}")
    ax.plot([], [], " ", label=f"Without Puerto Rico (51): r = {r51:.2f}, {_fmt_p(p51)}")

    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    if xfmt:
        ax.xaxis.set_major_formatter(xfmt)
    ax.set_ylim(bottom=0, top=d[y].max() * 1.12)
    pad = (d[x].max() - d[x].min()) * 0.04
    ax.set_xlim(d[x].min() - pad, d[x].max() + pad * 1.5)
    _titles(fig, title, subtitle)  # before labels: it changes the plot area

    # Put the legend where it covers the fewest points (legend_loc first).
    def make_legend(loc):
        lg = ax.legend(loc=loc, frameon=True, framealpha=0.95, edgecolor="none",
                       fontsize=13.5, handletextpad=0.5)
        lg.set_zorder(10)
        return lg

    pts = ax.transData.transform(d[[x, y]].to_numpy())
    best = None
    for loc in [legend_loc, "upper left", "upper right", "center right", "lower right",
                "upper center", "center left"]:
        lg = make_legend(loc)
        fig.canvas.draw()
        box = lg.get_window_extent().expanded(1.05, 1.1)
        covered = sum(box.contains(px, py) for px, py in pts)
        lg.remove()
        if best is None or covered < best[0]:
            best = (covered, loc)
    leg = make_legend(best[1])
    fig.canvas.draw()
    _place_labels(ax, d[x].to_numpy(), d[y].to_numpy(), d["state_abbreviation"].tolist(),
                  obstacles=[leg.get_window_extent().expanded(1.02, 1.05)])
    _source(fig, "Each dot is one of the 52 places (50 states, DC, Puerto Rico). "
                 "Complaints show who files, not who is harmed.")
    path = _savefig(fig, name)
    return path, d, stats_row


def fig03_scatter_income():
    df = load_state_rates()
    return _scatter(
        df, "median_household_income_usd", "complaints_per_1000_residents",
        "Median household income (US dollars, ACS 2020-2024)",
        "Complaints per 1,000 residents (2020-2024 total)",
        "Complaint rate vs state median household income, with an ordinary least squares trend line",
        "fig03_scatter_income",
        xfmt=mticker.FuncFormatter(lambda v, _: f"${v / 1000:.0f}k"),
        measure="state income")


def fig04_scatter_education():
    df = load_state_rates()
    return _scatter(
        df, "bachelors_degree_or_higher_pct", "complaints_per_1000_residents",
        "Adults 25+ with a bachelor's degree or higher (%)",
        "Complaints per 1,000 residents (2020-2024 total)",
        "Complaint rate vs share of adults with a bachelor's degree, with an OLS trend line",
        "fig04_scatter_education",
        xfmt=mticker.FuncFormatter(lambda v, _: f"{v:.0f}%"),
        measure="college education")


def fig08_scatter_poverty_ex_credit():
    df = ex_credit_rates()
    return _scatter(
        df, "poverty_rate_pct", "complaints_per_1000_ex_credit",
        "Residents below the poverty line (%)",
        "Complaints per 1,000 residents,\nexcluding credit reporting (2020-2024)",
        "Does the credit reporting surge hide a poverty pattern? Rate without credit reporting vs poverty",
        "fig08_scatter_poverty_ex_credit",
        xfmt=mticker.FuncFormatter(lambda v, _: f"{v:.0f}%"),
        measure="poverty", rate_label="complaint rates outside credit reporting",
        legend_loc="upper right")


# ----------------------------------------------------------------------
# 100% stacked bars by income quartile
# ----------------------------------------------------------------------
def _stacked_panel(ax, share: pd.DataFrame, colors: dict, ylabels: dict, min_label: float = 4.5,
                   right_text: dict | None = None, right_header: str | None = None) -> None:
    """Draw horizontal 100% stacked bars on ax.

    share: index = quartile 1..4, columns = groups, values in %. Segments of
    at least min_label % get a value label; every value is in the CSV.
    """
    quarts = list(share.index)
    ypos = np.arange(len(quarts))[::-1]  # Q1 at the top
    left = np.zeros(len(quarts))
    for group, color in colors.items():
        vals = share[group].to_numpy()
        ax.barh(ypos, vals, left=left, color=color, edgecolor="white", linewidth=2,
                height=0.7, label=group)
        for yy, l, v in zip(ypos, left, vals):
            if v >= min_label:
                ink = "white" if color == BLUE else TEXT
                ax.text(l + v / 2, yy, f"{v:.1f}%", ha="center", va="center", fontsize=14,
                        color=ink, fontweight="bold")
        left += vals
    ax.set_yticks(ypos, [ylabels[q] for q in quarts], fontsize=15, color=TEXT)
    ax.set_xlim(0, 100)
    ax.xaxis.set_major_formatter(mticker.PercentFormatter(decimals=0))
    ax.grid(axis="y", visible=False)
    ax.spines["left"].set_visible(False)
    ax.tick_params(axis="y", length=0)
    if right_text:
        for q, yy in zip(quarts, ypos):
            ax.text(101.5, yy, right_text[q], ha="left", va="center", fontsize=15, color=TEXT,
                    clip_on=False)
        ax.text(101.5, ypos[0] + 0.5, right_header, ha="left", va="bottom", fontsize=13,
                color=TEXT_2, clip_on=False)


def fig05_mix_income_quartile():
    """Product category share by median-income quartile.

    Credit reporting is 75-83% of every quartile, which squeezes the other
    categories into thin slivers. So the figure has two panels: (A) the
    full mix, (B) the mix of the complaints that are NOT credit reporting,
    where the differences between the smaller categories can be read.
    """
    _ensure_dirs()
    q = income_quartiles()
    cats = load_state_categories().merge(q[["state_abbreviation", "income_quartile"]],
                                         on="state_abbreviation")
    cats["category_group"] = np.where(cats["category_name"].isin(MAIN_CATEGORIES),
                                      cats["category_name"], OTHER_LABEL)
    counts = (cats.groupby(["income_quartile", "category_group"])["complaint_count"].sum()
              .unstack().fillna(0)[list(CATEGORY_COLORS)])
    share = 100 * counts.div(counts.sum(axis=1), axis=0)
    rest = counts.drop(columns=CREDIT)
    share_rest = 100 * rest.div(rest.sum(axis=1), axis=0)

    long = counts.stack().rename("complaint_count").reset_index()
    long["pct_of_quartile_complaints"] = [round(share.loc[a, b], 2)
                                          for a, b in zip(long.income_quartile, long.category_group)]
    long["pct_of_non_credit_complaints"] = [
        round(share_rest.loc[a, b], 2) if b != CREDIT else np.nan
        for a, b in zip(long.income_quartile, long.category_group)]
    _save_data(long, "fig05_mix_income_quartile")
    _save_data(q, "income_quartiles")

    cr = share[CREDIT]
    title = (f"The highest-income states have the smallest credit reporting share "
             f"({cr.loc[4]:.0f}% vs {cr.loc[1]:.0f}% in the lowest-income quartile)")
    subtitle = ("Product category mix of 2020-2024 complaints by state median-income quartile "
                "(13 places each)")
    labels = _quartile_labels(q)

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(14, 13), gridspec_kw={"hspace": 0.42})
    fig.subplots_adjust(left=0.2, right=0.97, bottom=0.19)
    _stacked_panel(ax1, share, CATEGORY_COLORS, labels, min_label=6)
    ax1.set_title("A. All complaints", loc="left", fontsize=18, pad=10)
    ax1.set_xlabel("Share of the quartile's complaints (%)")
    rest_colors = {k: v for k, v in CATEGORY_COLORS.items() if k != CREDIT}
    _stacked_panel(ax2, share_rest, rest_colors, labels, min_label=6)
    ax2.set_title("B. Complaints other than credit reporting", loc="left", fontsize=18, pad=10)
    ax2.set_xlabel("Share of the quartile's non-credit-reporting complaints (%)")
    handles, names = ax1.get_legend_handles_labels()
    fig.legend(handles, names, loc="lower left", bbox_to_anchor=(0.012, 0.055), ncol=3,
               frameon=False, fontsize=14, handlelength=1.2, columnspacing=1.5)
    _titles(fig, title, subtitle, width=72, gap_in=0.6)
    _source(fig, "Other = money transfer, vehicle loan, student loan, payday loan, debt or credit "
                 "management. Puerto Rico is in Q1. Small segments are unlabeled; all values are "
                 "in figures/data/fig05_mix_income_quartile.csv.")
    path = _savefig(fig, "fig05_mix_income_quartile")
    return path, long


def fig06_response_income_quartile():
    """Company response share by median-income quartile."""
    _ensure_dirs()
    q = income_quartiles()
    resp = load_state_responses().merge(q[["state_abbreviation", "income_quartile"]],
                                        on="state_abbreviation")  # inner join keeps the 52
    main = list(RESPONSE_COLORS)[:3]
    other = list(RESPONSE_COLORS)[3]
    resp["response_group"] = np.where(resp["company_response_to_consumer"].isin(main),
                                      resp["company_response_to_consumer"], other)
    counts = (resp.groupby(["income_quartile", "response_group"])["complaint_count"].sum()
              .unstack().fillna(0)[list(RESPONSE_COLORS)])
    share = 100 * counts.div(counts.sum(axis=1), axis=0)
    monetary = share["Closed with monetary relief"]
    relief = share["Closed with non-monetary relief"] + monetary

    long = counts.stack().rename("complaint_count").reset_index()
    long["pct_of_quartile_complaints"] = [round(share.loc[a, b], 2)
                                          for a, b in zip(long.income_quartile, long.response_group)]
    long = long.merge(relief.round(2).rename("any_relief_pct_of_quartile"),
                      left_on="income_quartile", right_index=True)
    _save_data(long, "fig06_response_income_quartile")

    spread = relief.max() - relief.min()
    if spread < 5:  # under 5 percentage points: call it similar
        title = (f"Companies give relief at similar rates in every income quartile "
                 f"({relief.min():.0f}% to {relief.max():.0f}% of complaints)")
    else:
        names = {1: "the lowest-income", 2: "the second", 3: "the third", 4: "the highest-income"}
        title = (f"Complaints from {names[relief.idxmax()]} quartile end in relief most often "
                 f"({relief.max():.0f}% vs {relief.min():.0f}% in {names[relief.idxmin()]})")
    subtitle = ("How companies closed 2020-2024 complaints, by state median-income quartile "
                "(13 places each)")
    right = {k: f"{relief[k]:.1f}%  ({monetary[k]:.1f}%)" for k in relief.index}

    fig, ax = plt.subplots(figsize=(14, 8.5))
    fig.subplots_adjust(left=0.2, right=0.8, top=0.78, bottom=0.27)
    _stacked_panel(ax, share, RESPONSE_COLORS, _quartile_labels(q), right_text=right,
                   right_header="Any relief\n(monetary part)")
    ax.set_xlabel("Share of the quartile's complaints (%)")
    ax.legend(loc="upper left", bbox_to_anchor=(-0.25, -0.13), ncol=2, frameon=False,
              fontsize=14, handlelength=1.2, columnspacing=1.5)
    _titles(fig, title, subtitle, width=70, gap_in=0.8)
    _source(fig, "Relief = monetary + non-monetary relief. Untimely, in-progress and unrecorded "
                 "responses are under 0.2% of each quartile. Puerto Rico is in Q1.")
    path = _savefig(fig, "fig06_response_income_quartile")
    return path, long


# ----------------------------------------------------------------------
# Annual trend by category
# ----------------------------------------------------------------------
def fig07_annual_category():
    """Annual complaints by product category, 2020-2024, in two panels.

    Credit reporting is about 80% of all complaints, so on one linear axis
    every other line would sit flat near zero. A log scale would show them
    but makes growth hard to read for a general audience. Two panels on
    linear axes are clearer: (A) credit reporting vs everything else,
    (B) the other categories on their own scale.
    """
    _ensure_dirs()
    a = load_annual_categories().copy()
    a["category_group"] = np.where(a["category_name"].isin(MAIN_CATEGORIES),
                                   a["category_name"], OTHER_LABEL)
    years = sorted(a["complaint_year"].unique())
    wide = (a.groupby(["complaint_year", "category_group"])["complaint_count"].sum()
            .unstack().reindex(years).fillna(0).astype("int64")[list(CATEGORY_COLORS)])
    non_credit = wide.drop(columns=CREDIT).sum(axis=1)

    long = wide.stack().rename("complaint_count").reset_index()
    long = pd.concat([long, pd.DataFrame({"complaint_year": years,
                                          "category_group": "All categories except credit reporting",
                                          "complaint_count": non_credit.to_numpy()})],
                     ignore_index=True)
    _save_data(long.sort_values(["category_group", "complaint_year"]), "fig07_annual_category")

    cr_growth = wide[CREDIT].iloc[-1] / wide[CREDIT].iloc[0]
    other_growth = non_credit.iloc[-1] / non_credit.iloc[0]
    title = (f"Credit reporting complaints grew {cr_growth:.1f}x from {years[0]} to {years[-1]}; "
             f"all other categories together grew {other_growth:.1f}x")

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16, 8.5), gridspec_kw={"wspace": 0.28})
    fig.subplots_adjust(left=0.07, right=0.985, top=0.78, bottom=0.17)
    millions = mticker.FuncFormatter(lambda v, _: "0" if v == 0 else f"{v / 1e6:.1f}M")
    thousands = mticker.FuncFormatter(lambda v, _: "0" if v == 0 else f"{v / 1e3:.0f}k")

    ax1.plot(years, wide[CREDIT], color=BLUE, lw=3, marker="o", ms=9, label=CREDIT)
    ax1.plot(years, non_credit, color=GRAY, lw=3, marker="o", ms=9,
             label="All other categories combined")
    ax1.set_title("A. Credit reporting vs everything else", loc="left", fontsize=18, pad=12)
    ax1.yaxis.set_major_formatter(millions)
    ax1.set_ylabel("Complaints received per year")
    ax1.set_ylim(0, wide[CREDIT].max() * 1.15)
    for series, txt_va in ((wide[CREDIT], "bottom"), (non_credit, "bottom")):
        ax1.annotate(f"{series.iloc[-1] / 1e6:.2f}M", (years[-1], series.iloc[-1]),
                     xytext=(0, 10), textcoords="offset points", ha="center", va=txt_va,
                     fontsize=14, color=TEXT)
    ax1.legend(loc="upper left", frameon=False)

    for group in list(CATEGORY_COLORS)[1:]:
        ax2.plot(years, wide[group], color=CATEGORY_COLORS[group], lw=2.5, marker="o", ms=8,
                 label=group)
    ax2.set_title("B. The other categories on their own scale", loc="left", fontsize=18, pad=12)
    ax2.yaxis.set_major_formatter(thousands)
    ax2.set_ylabel("Complaints received per year")
    ax2.set_ylim(0, wide.drop(columns=CREDIT).max().max() * 1.12)
    ax2.legend(loc="upper left", frameon=False, fontsize=13.5)
    for ax in (ax1, ax2):
        ax.set_xticks(years, [str(y) for y in years])
        ax.set_xlabel("Year received")
    _titles(fig, title, "Complaints received each year by product category (all complaints, "
                        "including those with no state)", width=80, gap_in=0.65)
    _source(fig, "Renamed CFPB products are grouped by category. Other = money transfer, vehicle "
                 "loan, student loan, payday loan, debt or credit management.")
    path = _savefig(fig, "fig07_annual_category")
    return path, long


# ----------------------------------------------------------------------
# Run everything
# ----------------------------------------------------------------------
def main() -> None:
    _ensure_dirs()
    stats_rows = []
    print("fig01_map_rate ...")
    p, _, how = fig01_map_rate()
    print(f"  saved {p} ({how})")
    print("fig02_map_rate_ex_credit ...")
    p, _, how = fig02_map_rate_ex_credit()
    print(f"  saved {p} ({how})")
    for fn in (fig03_scatter_income, fig04_scatter_education):
        print(f"{fn.__name__} ...")
        p, _, s = fn()
        stats_rows.append(s)
        print(f"  saved {p}  r = {s['pearson_r']:.3f}, p = {s['p_value']:.4f} "
              f"(without PR: r = {s['pearson_r_without_pr']:.3f}, p = {s['p_value_without_pr']:.4f})")
    for fn in (fig05_mix_income_quartile, fig06_response_income_quartile, fig07_annual_category):
        print(f"{fn.__name__} ...")
        p, _ = fn()
        print(f"  saved {p}")
    print("fig08_scatter_poverty_ex_credit ...")
    p, _, s = fig08_scatter_poverty_ex_credit()
    stats_rows.append(s)
    print(f"  saved {p}  r = {s['pearson_r']:.3f}, p = {s['p_value']:.4f} "
          f"(without PR: r = {s['pearson_r_without_pr']:.3f}, p = {s['p_value_without_pr']:.4f})")
    _save_data(pd.DataFrame(stats_rows), "scatter_correlations")
    print(f"Data behind each figure: {DATA_OUT_DIR}")


if __name__ == "__main__":
    main()
