"""
USDA Agricultural Prices — price-cost margins dashboard.

Two-panel "prices paid vs. prices received" chart for crop and livestock farms,
rebased to a common base year, with month-over-month and year-over-year views
of the same series.

Run: python app.py
"""

import os
from functools import lru_cache

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from dash import Dash, Input, Output, State, ctx, dcc, html

import fetch_data

# ── Configuration ─────────────────────────────────────────────────────────────

DEFAULT_BASE = (2011, 0)  # (year, month), with month 0 meaning that whole year's average.
                          # (2011, 0) is NASS's own base, so the default shows the published
                          # values. None = most recent month.
START = "2011-01"         # default first month plotted; users can change the range

PANELS = ["Crop farms", "Livestock farms"]

TITLE = "Agricultural Sector Price-Cost Margins"
BETA = False  # shows a "Beta" tag next to the title when True
SUBTITLE = (
    "Source: USDA NASS Agricultural Prices — prices farmers pay for inputs vs. "
    "prices they receive, monthly, {first}–{last}"
)
DISCLAIMER = "Independent project, not affiliated with or endorsed by USDA."
REPO_URL = "https://github.com/ezra-butcher/ag-prices-viz"


# ── Palette ───────────────────────────────────────────────────────────────────

INK = "#14532d"           # headline green
BODY = "#3f4a45"
COLOR_COSTS = "#c0392b"
COLOR_PRICES = "#166b4f"
FILL_SQUEEZE = "#f6b4ae"  # costs above prices
FILL_MARGIN = "#a9e0c1"   # prices above costs
GRID = "#e6e6e2"
AXIS = "#9aa3a0"

# ── Data ──────────────────────────────────────────────────────────────────────

df = fetch_data.load_cache()


# Raw NASS values (2011 = 100) on a shared monthly date grid, one frame per panel
raw_full = {
    panel: (
        df[df["panel"] == panel]
        .pivot(index="date", columns="series", values="value")
        .dropna().sort_index()
    )
    for panel in PANELS
}

FIRST_DATE = max(w.index.min() for w in raw_full.values())   # earliest month with every series
LAST_DATE = min(w.index.max() for w in raw_full.values())

# A base year must have all twelve months for every series, otherwise its mean
# is skewed by season
BASE_YEARS = sorted(
    set.intersection(*(
        set(w.groupby(w.index.year).size().loc[lambda n: n == 12].index)
        for w in raw_full.values()
    ))
)
# Prices paid is only quarterly before the first complete year, which would plot as
# gaps, so the history starts there
raw_full = {p: w.loc[f"{BASE_YEARS[0]}-01-01":] for p, w in raw_full.items()}
FIRST_DATE = max(w.index.min() for w in raw_full.values())
FIRST_YEAR, LAST_YEAR = FIRST_DATE.year, LAST_DATE.year

MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
N_MONTHS = (LAST_DATE.year - FIRST_DATE.year) * 12 + LAST_DATE.month - FIRST_DATE.month   # slider max


def base_valid(year: int, month: int) -> bool:
    """month 0 = the whole year's average, which needs all twelve months."""
    if month == 0:
        return year in BASE_YEARS
    ts = pd.Timestamp(year=year, month=month, day=1)
    return all(ts in w.index for w in raw_full.values())


def base_label(year: int, month: int) -> str:
    return f"{year} avg" if month == 0 else f"{MONTH_NAMES[month - 1]} {year}"


BASE_DEFAULT = (LAST_DATE.year, LAST_DATE.month) if DEFAULT_BASE is None else tuple(DEFAULT_BASE)
if not base_valid(*BASE_DEFAULT):
    raise ValueError(f"DEFAULT_BASE {BASE_DEFAULT} is not a month or complete year in the data")


def rebase(wide: pd.DataFrame, base_year: int, base_month: int) -> pd.DataFrame:
    """Rescale each series so its value in the base period equals 100: a single
    month, or (month 0) the mean of the base year's twelve months."""
    rows = wide[wide.index.year == base_year]
    if base_month:
        rows = rows[rows.index.month == base_month]
    return wide / rows.mean() * 100.0


def _window(start: str, end: str) -> slice:
    """Inclusive month window; start and end are "YYYY-MM"."""
    return slice(pd.Timestamp(start), pd.Timestamp(end))


def level_data(base_year: int, base_month: int, start: str, end: str) -> dict:
    """Series rebased to the base period, cut to the plotted months. The base is
    applied to the full history first, so it works for any range."""
    return {p: rebase(raw_full[p], base_year, base_month).loc[_window(start, end)] for p in PANELS}


VIEW_LEVEL, VIEW_MOM, VIEW_YOY = "level", "mom", "yoy"
VIEW_LAGS = {VIEW_MOM: 1, VIEW_YOY: 12}
VIEW_LABELS = {
    VIEW_MOM: "Change from prior month (%)",
    VIEW_YOY: "Change from a year earlier (%)",
}


def pct_change(wide: pd.DataFrame, lag: int) -> pd.DataFrame:
    """Percent change over `lag` months on a calendar-monthly grid, so a missing
    month yields no value rather than a change measured over a longer span.
    Unaffected by the base year: rebasing multiplies by a constant."""
    return wide.asfreq("MS").pct_change(lag, fill_method=None).mul(100.0).dropna()


def _with_crossings(dates, costs, prices):
    """Insert interpolated points where the two series cross.

    Without this the min/max fill traces leave small triangular slivers of the
    wrong colour at each crossover, because the shaded region only changes
    colour at grid points.
    """
    x = list(dates.astype("int64"))
    c, p = list(costs), list(prices)
    out_x, out_c, out_p = [x[0]], [c[0]], [p[0]]
    for i in range(1, len(x)):
        d0, d1 = (c[i - 1] - p[i - 1]), (c[i] - p[i])
        if d0 * d1 < 0:                      # sign flip -> exact crossing between
            t = d0 / (d0 - d1)
            xc = x[i - 1] + t * (x[i] - x[i - 1])
            yc = c[i - 1] + t * (c[i] - c[i - 1])
            out_x.append(xc)
            out_c.append(yc)
            out_p.append(yc)
        out_x.append(x[i])
        out_c.append(c[i])
        out_p.append(p[i])
    return (
        pd.to_datetime(np.array(out_x).astype("int64")),
        np.array(out_c),
        np.array(out_p),
    )


# ── Figure ────────────────────────────────────────────────────────────────────

FIG_HEIGHT = 430
FIG_MARGIN = dict(l=60, r=95, t=34, b=30)
LABEL_MIN_GAP_PX = 15   # minimum vertical distance between the two end labels

def _label_shifts(costs_end: float, prices_end: float, px_per_point: float) -> dict:
    """Vertical pixel offsets that keep the two end-of-line labels apart.

    Where the series end close together their labels would overprint, so the
    higher series' label moves up and the lower one down by just enough to
    reach LABEL_MIN_GAP_PX. When the lines are already far apart both stay put.
    """
    gap_px = abs(costs_end - prices_end) * px_per_point
    push = max(0.0, LABEL_MIN_GAP_PX - gap_px) / 2
    sign = 1 if costs_end >= prices_end else -1
    return {"Costs": sign * push, "Prices": -sign * push}


@lru_cache(maxsize=None)
def build_figure(base_year: int, base_month: int, start: str, end: str) -> go.Figure:
    panel_data = level_data(base_year, base_month, start, end)
    y_range = (
        min(w.min().min() for w in panel_data.values()) - 5,
        max(w.max().max() for w in panel_data.values()) + 8,
    )
    px_per_point = (FIG_HEIGHT - FIG_MARGIN["t"] - FIG_MARGIN["b"]) / (y_range[1] - y_range[0])
    fig = make_subplots(
        rows=1,
        cols=2,
        shared_yaxes=True,
        horizontal_spacing=0.16,
        subplot_titles=[p.upper() for p in PANELS],
    )

    for col, panel in enumerate(panel_data, start=1):
        wide = panel_data[panel]
        dates, costs, prices = wide.index, wide["Costs"].to_numpy(), wide["Prices"].to_numpy()
        fx, fc, fp = _with_crossings(dates, costs, prices)
        shifts = _label_shifts(costs[-1], prices[-1], px_per_point)

        # Conditional band: two fill pairs, each anchored to the costs line.
        # min(costs, prices) shades only where costs sit above prices, and
        # max(costs, prices) only where prices sit above costs.
        for bound, fill in (
            (np.minimum(fc, fp), FILL_SQUEEZE),
            (np.maximum(fc, fp), FILL_MARGIN),
        ):
            fig.add_trace(
                go.Scatter(
                    x=fx, y=fc, mode="lines", line=dict(width=0),
                    hoverinfo="skip", showlegend=False,
                ),
                row=1, col=col,
            )
            fig.add_trace(
                go.Scatter(
                    x=fx, y=bound, mode="lines", line=dict(width=0),
                    fill="tonexty", fillcolor=fill,
                    hoverinfo="skip", showlegend=False,
                ),
                row=1, col=col,
            )

        for name, values, color in (
            ("Costs", costs, COLOR_COSTS),
            ("Prices", prices, COLOR_PRICES),
        ):
            fig.add_trace(
                go.Scatter(
                    x=dates, y=values, mode="lines", name=name,
                    line=dict(color=color, width=1.8),
                    showlegend=False,
                    hovertemplate=f"{name}: %{{y:.1f}}<extra></extra>",
                ),
                row=1, col=col,
            )
            # End-point dot and label, mirroring the source chart
            fig.add_trace(
                go.Scatter(
                    x=[dates[-1]], y=[values[-1]], mode="markers",
                    marker=dict(color=color, size=6),
                    hoverinfo="skip", showlegend=False,
                ),
                row=1, col=col,
            )
            fig.add_annotation(
                x=dates[-1], y=values[-1],
                text=f"<b>{name} {values[-1]:.0f}</b>",
                xanchor="left", xshift=9, yshift=shifts[name], yanchor="middle",
                showarrow=False, font=dict(size=11, color=color),
                row=1, col=col,
            )

        fig.add_hline(
            y=100, line=dict(color=AXIS, width=1, dash="dash"),
            row=1, col=col,
        )


    # Subplot titles are the only annotations added before ours — left-align
    # them over their panels instead of centring.
    for ann, x in zip(fig.layout.annotations[: len(PANELS)], (0.0, 0.58)):
        ann.update(
            x=x, xanchor="left", xref="paper",
            font=dict(size=12.5, color=INK, family="Helvetica Neue, Arial, sans-serif"),
        )

    first = min(w.index.min() for w in panel_data.values())
    last = max(w.index.max() for w in panel_data.values())
    dtick = 20 if y_range[1] - y_range[0] < 180 else 50
    return _finish(fig, list(y_range), dtick, 100, f"Index ({base_label(base_year, base_month)} = 100)", first, last)


def _x_dtick(first: pd.Timestamp, last: pd.Timestamp) -> str:
    """Tick spacing that keeps the date labels from crowding as the range grows."""
    years = (last - first).days / 365.25
    return "M24" if years <= 10 else "M36" if years <= 20 else "M60"


def _finish(fig: go.Figure, y_range: list, dtick, tick0, y_title: str,
            first: pd.Timestamp, last: pd.Timestamp) -> go.Figure:
    """Axes, panel titles and layout shared by the level and change views."""
    # Subplot titles are the only annotations added before ours — left-align
    # them over their panels instead of centring.
    for ann, x in zip(fig.layout.annotations[: len(PANELS)], (0.0, 0.58)):
        ann.update(
            x=x, xanchor="left", xref="paper",
            font=dict(size=12.5, color=INK, family="Helvetica Neue, Arial, sans-serif"),
        )
    fig.update_xaxes(
        range=[first - pd.DateOffset(months=3), last + pd.DateOffset(months=3)],
        dtick=_x_dtick(first, last), tickformat="%b %Y", hoverformat="%b %Y",
        showgrid=True, gridcolor=GRID,
        showline=True, linecolor=AXIS, ticks="outside", tickcolor=AXIS,
        tickfont=dict(size=10, color=BODY),
    )
    fig.update_yaxes(
        range=y_range, dtick=dtick, tick0=tick0,
        showgrid=True, gridcolor=GRID,
        showline=False, zeroline=False,
        tickfont=dict(size=10, color=BODY),
    )
    fig.update_yaxes(
        title_text=y_title, title_font=dict(size=10.5, color=BODY), row=1, col=1,
    )
    fig.update_layout(
        height=FIG_HEIGHT,
        margin=FIG_MARGIN,
        plot_bgcolor="white",
        paper_bgcolor="white",
        font=dict(family="Helvetica Neue, Arial, sans-serif", color=BODY),
        hovermode="x unified",
        hoverlabel=dict(bgcolor="white", font_size=11),
    )
    return fig


@lru_cache(maxsize=None)
def build_change_figure(view: str, start: str, end: str) -> go.Figure:
    """Month-over-month or year-over-year % change of the same two series per
    panel. Lines only: the green/red band means prices vs. costs *levels*, which
    doesn't carry over to rates of change."""
    lag = VIEW_LAGS[view]
    changes = {
        panel: pct_change(raw_full[panel], lag).loc[_window(start, end)] for panel in PANELS
    }
    lo = min(c.min().min() for c in changes.values())
    hi = max(c.max().max() for c in changes.values())
    pad = (hi - lo) * 0.06
    y_range = [lo - pad, hi + pad]
    px_per_pt = (FIG_HEIGHT - FIG_MARGIN["t"] - FIG_MARGIN["b"]) / (y_range[1] - y_range[0])

    fig = make_subplots(
        rows=1, cols=2, shared_yaxes=True, horizontal_spacing=0.16,
        subplot_titles=[p.upper() for p in PANELS],
    )
    for col, panel in enumerate(PANELS, start=1):
        ch = changes[panel]
        shifts = _label_shifts(ch["Costs"].iloc[-1], ch["Prices"].iloc[-1], px_per_pt)
        for name, color in (("Costs", COLOR_COSTS), ("Prices", COLOR_PRICES)):
            vals = ch[name]
            fig.add_trace(
                go.Scatter(
                    x=vals.index, y=vals.values, mode="lines", name=name,
                    line=dict(color=color, width=1.6), showlegend=False,
                    hovertemplate=f"{name}: %{{y:+.1f}}%<extra></extra>",
                ),
                row=1, col=col,
            )
            fig.add_trace(
                go.Scatter(
                    x=[vals.index[-1]], y=[vals.iloc[-1]], mode="markers",
                    marker=dict(color=color, size=6), hoverinfo="skip", showlegend=False,
                ),
                row=1, col=col,
            )
            fig.add_annotation(
                x=vals.index[-1], y=vals.iloc[-1],
                text=f"<b>{name} {vals.iloc[-1]:+.1f}%</b>",
                xanchor="left", xshift=9, yshift=shifts[name], yanchor="middle",
                showarrow=False, font=dict(size=11, color=color), row=1, col=col,
            )
        fig.add_hline(y=0, line=dict(color=AXIS, width=1, dash="dash"), row=1, col=col)

    first = min(c.index.min() for c in changes.values())
    last = max(c.index.max() for c in changes.values())
    return _finish(fig, y_range, None, None, VIEW_LABELS[view], first, last)


# ── App ───────────────────────────────────────────────────────────────────────

# Set DASH_URL_BASE_PATHNAME (e.g. "/ag-prices/", both slashes required) when
# serving behind a path-mounted proxy such as a shared Tailscale Funnel port.
app = Dash(
    __name__,
    title="USDA Price-Cost Margins",
    url_base_pathname=os.environ.get("DASH_URL_BASE_PATHNAME", "/"),
)
server = app.server

# The Dates slider runs over month numbers; this lets its tooltip show "Mar 2011".
# FIRST_DATE is always a January (history starts at the first complete year).
app.index_string = app.index_string.replace(
    "{%scripts%}",
    "{%scripts%}<script>window.dccFunctions = window.dccFunctions || {};"
    f"window.dccFunctions.monthLabel = function (i) {{ var m = {MONTH_NAMES!r};"
    f"return m[i % 12] + ' ' + ({FIRST_DATE.year} + Math.floor(i / 12)); }};</script>",
)


def subtitle(start: str, end: str) -> str:
    first, last = pd.Timestamp(start), pd.Timestamp(end)
    return f"{SUBTITLE.format(first=f'{first:%B %Y}', last=f'{last:%B %Y}')}. {DISCLAIMER}"


def month_at(i: int) -> pd.Timestamp:
    return FIRST_DATE + pd.DateOffset(months=int(i))


def index_of(month: str) -> int:
    ts = pd.Timestamp(month)
    return (ts.year - FIRST_DATE.year) * 12 + ts.month - FIRST_DATE.month


def normalise_range(lo: int, hi: int) -> tuple:
    """Slider indices -> ("YYYY-MM", "YYYY-MM"), clamped and at least two months apart."""
    lo, hi = sorted((max(0, min(int(lo), N_MONTHS)), max(0, min(int(hi), N_MONTHS))))
    if lo == hi:
        lo, hi = (lo, hi + 1) if hi < N_MONTHS else (lo - 1, hi)
    return f"{month_at(lo):%Y-%m}", f"{month_at(hi):%Y-%m}"


# One-click bases next to the dropdowns: the most recent month, and NASS's own base
# (2011 average), which shows the published values unchanged. Month 0 = year average.
PRESETS = [
    ("base-latest", "Latest month",
     (LAST_DATE.year, LAST_DATE.month)),
    ("base-published", "As published by USDA", (2011, 0)),
]


def base_month_options(year: int) -> list:
    """Months of `year` present in the data, plus the year average when it is complete."""
    opts = [{"label": "Year avg", "value": 0}] if base_valid(year, 0) else []
    opts += [
        {"label": m, "value": i} for i, m in enumerate(MONTH_NAMES, start=1) if base_valid(year, i)
    ]
    return opts


def year_dropdown(id_: str, value: int):
    return dcc.Dropdown(
        id=id_, value=value, clearable=False, searchable=False, className="dd-year",
        options=[{"label": str(y), "value": y} for y in range(LAST_YEAR, FIRST_YEAR - 1, -1)],
    )


def legend_key(color: str, label: str):
    return html.Span(
        [html.Span(className="swatch", style={"backgroundColor": color}), label],
        className="legend-key",
    )


app.layout = html.Div(
    className="page",
    children=[
        html.H1(
            [TITLE] + ([html.Span("Beta", className="beta-tag")] if BETA else []),
            className="title",
        ),
        html.P(
            subtitle(START, f"{LAST_DATE:%Y-%m}"),
            id="subtitle", className="subtitle",
        ),
        html.Div(
            className="view-toggle",
            children=[
                html.Label("View", htmlFor="view"),
                dcc.RadioItems(
                    id="view", value=VIEW_LEVEL, inline=True,
                    options=[
                        {"label": "Index", "value": VIEW_LEVEL},
                        {"label": "Month-over-month % change", "value": VIEW_MOM},
                        {"label": "Year-over-year % change", "value": VIEW_YOY},
                    ],
                ),
            ],
        ),
        html.Div(
            className="range-control",
            children=[
                html.Label("Dates"),
                dcc.RangeSlider(
                    id="dates", min=0, max=N_MONTHS, step=1, pushable=1, allowCross=False,
                    value=[index_of(START), N_MONTHS], allow_direct_input=False,
                    marks={i: str(FIRST_DATE.year + i // 12) for i in range(0, N_MONTHS + 1, 60)},
                    tooltip={"placement": "top", "always_visible": True, "transform": "monthLabel"},
                ),
            ],
        ),
        html.Div(
            id="base-control", className="base-control",
            children=[
                html.Label("Base (= 100)"),
                *[
                    html.Button(label, id=id_, n_clicks=0, className="preset")
                    for id_, label, _ in PRESETS
                ],
                html.Span("or", className="preset-or"),
                dcc.Dropdown(
                    id="base-month", value=BASE_DEFAULT[1], clearable=False, searchable=False,
                    className="dd-month", options=base_month_options(BASE_DEFAULT[0]),
                ),
                year_dropdown("base-year", BASE_DEFAULT[0]),
            ],
        ),
        dcc.Graph(
            id="squeeze",
            figure=build_figure(*BASE_DEFAULT, START, f"{LAST_DATE:%Y-%m}"),
            config={"displaylogo": False, "responsive": True,
                    "modeBarButtonsToRemove": ["select2d", "lasso2d", "autoScale2d"]},
        ),
        html.P(id="calc-note", className="calc-note"),
        html.P(id="read-note", className="calc-note"),
        html.Div(
            id="legend",
            className="legend",
            children=[
                legend_key(FILL_SQUEEZE, "Costs up more than prices since base"),
                legend_key(FILL_MARGIN, "Prices up more than costs since base"),
            ],
        ),
        html.Div(
            className="footer",
            children=[
                html.A("View on GitHub", href=REPO_URL, target="_blank", className="repo-link"),
            ],
        ),
    ],
)


@app.callback(
    Output("base-year", "value"),
    Output("base-month", "value", allow_duplicate=True),
    *[Input(id_, "n_clicks") for id_, _, _ in PRESETS],
    prevent_initial_call=True,
)
def pick_preset(*_):
    return {id_: base for id_, _, base in PRESETS}[ctx.triggered_id]


@app.callback(
    Output("base-month", "options"),
    Output("base-month", "value"),
    Input("base-year", "value"),
    State("base-month", "value"),
)
def sync_base_month(year, current):
    """Offer only the months that exist for the chosen year (the latest year is partial)."""
    opts = base_month_options(year)
    values = [o["value"] for o in opts]
    return opts, current if current in values else values[-1]


@app.callback(
    *[Output(id_, "className") for id_, _, _ in PRESETS],
    Input("base-year", "value"),
    Input("base-month", "value"),
)
def mark_active_preset(year, month):
    """Highlight the preset that matches the dropdowns, if any."""
    return [("preset active" if (year, month) == base else "preset") for _, _, base in PRESETS]


READ_NOTE = (
    "The shading compares changes since the base period, when both lines equal 100: green "
    "where prices have risen more (or fallen less) than costs, red where costs have. It is "
    "not a dollar margin, and choosing a different base changes it."
)


@app.callback(
    Output("squeeze", "figure"),
    Output("legend", "style"),
    Output("calc-note", "children"),
    Output("base-control", "style"),
    Output("subtitle", "children"),
    Output("read-note", "children"),
    Input("view", "value"),
    Input("base-year", "value"),
    Input("base-month", "value"),
    Input("dates", "value"),
)
def update_view(view, base_year, base_month, dates):
    start, end = normalise_range(*dates)
    head = subtitle(start, end)
    if view == VIEW_LEVEL:
        if not base_valid(base_year, base_month):       # transient while the month list refreshes
            base_year, base_month = BASE_DEFAULT
        note = (
            "Index values as published by USDA (2011 = 100)." if (base_year, base_month) == (2011, 0) else
            f"USDA publishes these indexes on a 2011 = 100 base; the app rebases them "
            f"so {base_label(base_year, base_month)} = 100."
        )
        return build_figure(base_year, base_month, start, end), {}, note, {}, head, READ_NOTE
    # The shading legend and base only apply to the level view; flag the figures
    # as calculated so they aren't read as published USDA values.
    return (
        build_change_figure(view, start, end), {"display": "none"},
        "Percent changes are calculated from the NASS index series shown in the "
        "index view; they are not published by USDA.",
        {"display": "none"}, head, "",
    )


if __name__ == "__main__":
    app.run(debug=False, host="127.0.0.1", port=8053)
