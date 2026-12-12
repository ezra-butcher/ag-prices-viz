# USDA Price-Cost Margins Dashboard

An interactive dashboard comparing the prices farmers **pay** for inputs against the prices they **receive** for what they sell, split between crop farms and livestock farms, monthly since 1995.

Built with Plotly Dash.

> This is an independent project built on publicly available data. It is not
> affiliated with or endorsed by the U.S. Department of Agriculture.

![Dashboard screenshot showing crop and livestock prices received against prices paid, indexed to 2011 = 100](docs/screenshot.png)

## Status

A two-panel chart of prices paid against prices received for crop and livestock
farms, with a **View** toggle between the index level, month-over-month % change and
year-over-year % change, plus date-range and base-period controls.

## Credits

Claude Opus 5 was used in the development of this tool.

## Data Source

[USDA NASS Quick Stats API](https://quickstats.nass.usda.gov/api) — the monthly index
series published in the *Agricultural Prices* report. Requires a free API key.

Four national monthly series are pulled, all on NASS's 2011 = 100 base:

| Panel | Series | NASS `short_desc` |
|---|---|---|
| Crop farms | Prices received | `CROP TOTALS - INDEX FOR PRICE RECEIVED, 2011` |
| Crop farms | Prices paid | `CROP SECTOR - INDEX FOR PRICE PAID, 2011` |
| Livestock farms | Prices received | `ANIMAL TOTALS, INCL PRODUCTS - INDEX FOR PRICE RECEIVED, 2011` |
| Livestock farms | Prices paid | `ANIMAL SECTOR - INDEX FOR PRICE PAID, 2011` |

Note NASS's own naming asymmetry: prices *received* indexes are keyed on `... TOTALS`
commodities, prices *paid* indexes on `... SECTOR` ones.

The cache keeps the raw 2011 = 100 values as published. The app rebases them on
request (see Views). Prices-paid data is monthly from 1995 onward (quarterly
1990–1994), so the app's history starts in 1995, and a **Dates** slider selects the
plotted range by month (default `START` to the latest month).

## Views

- **Index** — the NASS series rebased so a user-chosen **base** equals 100. Two
  presets give one-click bases ("Latest month", and "As published by USDA", the 2011
  average, which is the default), and month and year dropdowns pick any other month, or a complete year's
  average ("Year avg"). The base is a free choice, so the shading changes with it:
  prices and costs are each rebased to 100 in the base period, so the chart shows
  which has moved more *since then*, not a published ratio. A single month is a noisier
  base than a year average, particularly for prices received; with the latest month as
  the base every line ends at exactly 100. A footnote under the chart explains how to
  read the shading.
- **Month-over-month % change** and **Year-over-year % change** — calculated in the app
  from the same series, so they are not USDA-published figures and the app says so
  beneath the chart. Changes are measured on a calendar-monthly grid, so a missing
  month gives no value rather than a change over a longer span. The first plotted
  month uses data from before the selected start month, so the lines begin at the
  same date as the level view. A percent change is the same on the rebased index as on the raw index.

The green/red shading applies to the level view only; it compares the two levels,
which has no equivalent for rates of change.

## Chart Construction

- Each panel shades the gap between the two lines: **green** where prices have risen
  more (or fallen less) than costs since the base period, **red** where costs have.
  Both lines equal 100 in the base period, so this is a comparison of changes, not a
  dollar margin.
- The shaded band inserts interpolated points at each crossover, so the colour
  changes exactly where the lines cross rather than at the next month's grid point.

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env      # then add your NASS API key
```

## Usage

```bash
.venv/bin/python fetch_data.py    # refresh data/ag_prices.parquet
.venv/bin/python app.py           # serve on http://127.0.0.1:8053
```

Or both at once with `./run.sh` (expects the venv to be active).

The API key is only needed to fetch. The app runs fine against an existing
`data/ag_prices.parquet`.

## Configuration

Constants at the top of `app.py`:

| Constant | Purpose |
|---|---|
| `DEFAULT_BASE` | Default base: `(year, month)`, where month `0` means that year's average. The default `(2011, 0)` is NASS's own base, so the chart opens on the published values; `None` means the most recent month |
| `START` | Default first month plotted (`"YYYY-MM"`); users change the range with the Dates slider |
| `TITLE` / `SUBTITLE` | Headline text |
| `BETA` | Shows or hides the "Beta" tag next to the title |

## Requirements

Python 3.9+ (developed on 3.9; the container image uses 3.12). See `requirements.txt`.

## License

MIT
