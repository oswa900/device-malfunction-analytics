# Device Malfunction Analytics

[![CI](https://github.com/oswa900/device-malfunction-analytics/actions/workflows/ci.yml/badge.svg)](https://github.com/oswa900/device-malfunction-analytics/actions/workflows/ci.yml)

A data pipeline and interactive dashboard for exploring public medical device
malfunction reports from the [openFDA API](https://open.fda.gov/apis/device/event/).
It is designed to download, check, and analyze millions of reports.

![Dashboard with synthetic data](docs/images/dashboard.png)

> **The current dashboard uses 1,000,000 synthetic reports, not openFDA results.**
> The real download has not been run yet because it needs a free API key.
>
> This is an academic project with no connection to the FDA. Reports may be
> incomplete or unverified, and they do not prove that a device failed or why.
> **Do not use this project to make medical decisions.**

## Problem

On November 30, 2026, the API listed **26.8 million device reports**, including
**16.8 million malfunction reports**. Analyzing this much data creates several
challenges:

- Downloads can be interrupted, and the data can change while they are running.
- One report can repeat the same problem.
- The API includes contact, patient, and free-text fields that are not needed.
- Joining tables before counting can give the wrong totals.

## Solution

```mermaid
flowchart LR
    A[openFDA API] -->|pages| B[Python<br/>clean and reduce]
    B --> C[(Parquet files<br/>by month)]
    C --> D{Complete<br/>month?}
    D -- Yes --> E[DuckDB<br/>SQL analysis]
    D -- No --> F[Continue or<br/>restart]
    E --> G[CSV, charts,<br/>and report]
    E --> H[Small JSON<br/>summary]
    H --> I[React dashboard]
```

- **Downloads can continue.** Each page is saved before its progress. If the
  program stops between these steps, it downloads that page again and replaces
  its files, so no page is missing or counted twice.
- **Only complete months are analyzed.** The expected, downloaded, and saved
  report totals must match, and every report key must be unique.
- **Changes are detected.** If openFDA updates its data during a download, the
  month is marked as a mismatch. Run the command again to restart that month.
- **Less data is saved.** Manufacturers, contact details, patients, and free text
  are not stored. The website receives summaries, not individual reports.
- **The API key is protected.** It is only sent to the openFDA endpoint and is
  never added to a URL. Redirects and next-page links to other sites are not used.
- **The website does not need a server or an API key.** It uses a JSON file of
  about 0.1 MB with the demo data. Real data may create a larger file.

## Dashboard

- Filter by period and medical specialty. All results use the same filters.
- Explore monthly trends, common problems, product types, and reporting delays.
- Find product increases that may need review and check data quality.
- Use the charts with a mouse, touch, or keyboard. Line charts also have tables.
- Choose a light or dark theme on a computer or phone.

<img src="docs/images/dashboard-mobile.png" alt="Dashboard on a phone in dark mode" width="260">

## Results

| Check | Result |
|---|---|
| Python tests | 58 passed, with no internet access in the download tests |
| Website tests | 29 passed |
| Browser checks in Microsoft Edge | 27 passed, including several screen sizes |
| SQL and TypeScript | Same totals, rankings, and increases for the unfiltered demo data |
| Known change in the synthetic data | The added increase was found (`S020`), with no other alerts |

**Performance with 1,000,000 synthetic reports.** Each step was measured once on a
laptop with an Intel Core Ultra 5 135U and 15.5 GB of RAM:

| Step | Time | Maximum Python memory |
|---|---:|---:|
| Create, clean, save, and check the reports | 94.5 s | Not measured |
| Analyze the data and create the report | 10.9 s | 248 MB |
| Create the website data | 15.3 s | 277 MB |

In an earlier run with the same number of reports, the Parquet files used 21 MB.
Synthetic data repeats many values, so **real data may use more space**. These
results do not include API download time.

## Technologies

| Technology | Purpose |
|---|---|
| Python and Requests | Download data with speed limits and retries |
| PyArrow and Parquet | Save compressed data by column |
| DuckDB and SQL | Analyze many files without a database server |
| TypeScript and React | Interactive dashboard and filters |
| SVG and CSS | Custom responsive charts without a chart library |
| Vite | Run and build the website |
| pytest and Vitest | Automated tests |
| Matplotlib | Charts for the Markdown report |

## Getting started

The Python commands below are for Windows PowerShell and were tested with Python
3.11. The website was tested with Node.js 22.

### View the dashboard

The synthetic summary is already included, so you do not need Python or an API key.

```powershell
git clone https://github.com/oswa900/device-malfunction-analytics.git
cd device-malfunction-analytics\web
npm ci
npm run dev
```

Open the address shown in the terminal. To create the website files, run
`npm run build`. The result is saved in `web/dist/`.

### Set up Python

Run these commands from the project folder:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

### Use synthetic data

```powershell
.\.venv\Scripts\python.exe -m scripts.create_synthetic_data --rows 1000000
.\.venv\Scripts\python.exe -m malfunctions analyze --data-dir data\synthetic
.\.venv\Scripts\python.exe -m malfunctions export-web --data-dir data\synthetic
```

The first command needs a new or empty folder. To run it again, choose another
folder with `--data-dir` and use that folder in all three commands.

### Download real data

1. Get a free key from the
   [openFDA authentication page](https://open.fda.gov/apis/authentication/) and
   read its terms.
2. Copy the settings file, then add your key to `.env`. Git ignores this file:

   ```powershell
   Copy-Item .env.example .env
   ```

3. Check the number of reports **before downloading them**. This uses one request
   for each month:

   ```powershell
   .\.venv\Scripts\python.exe -m malfunctions plan --start 2024-01 --end 2024-07
   ```

4. Choose a period based on those totals, then download and analyze it. Use at
   least four consecutive months so that increases can be checked:

   ```powershell
   .\.venv\Scripts\python.exe -m malfunctions download --start 2024-01 --end 2024-07
   .\.venv\Scripts\python.exe -m malfunctions status
   .\.venv\Scripts\python.exe -m malfunctions analyze
   .\.venv\Scripts\python.exe -m malfunctions export-web
   ```

If the download stops, run the same command again. By default, each run uses up to
2,000 requests and makes no more than 2 requests per second. openFDA's documented
limits with a key are 240 requests per minute and 120,000 per day.

`export-web` replaces the synthetic data used by the website. The dashboard then
shows openFDA as its source. Run the website tests again before publishing it.

| Exit code | Meaning |
|---:|---|
| 0 | Completed |
| 1 | Error |
| 2 | The download is incomplete or does not match, or the command is not valid |

### Run the tests

```powershell
.\.venv\Scripts\python.exe -m pytest
cd web
npm test
npm run build
```

The browser checks were run separately and are not included in these commands.

## How to read the results

- **Reports are not failure rates.** The data does not show how many devices are in
  use. A product with more reports is not necessarily less safe.
- **Problem percentages can add up to more than 100%.** One report can have several
  different problems, but each problem is counted only once per report.
- **Monthly trends use reports per day** because months have different lengths.
- **An increase is only a reason to look closer.** The daily average must be at
  least twice the median of the 3 previous months. There must also be at least 100
  reports in the month and 100 in those 3 months combined. This is a simple rule,
  not a statistical test. Changes in reporting can also cause an increase.
- **Medians cannot be added up or averaged.** They are calculated from the reports
  for each month and specialty.

## Project structure

```text
malfunctions/  Python download, analysis, and export code
sql/           DuckDB queries for the analysis and website
scripts/       Synthetic data generator
tests/         Python tests and a fake API
web/           React and TypeScript website, with its tests
docs/          Technical documentation (in Spanish) and screenshots
```

## Known limitations

- **The real API download has not been tested.** Its data may reveal new cases.
- Each report is classified using only its first device.
- Different reports can describe the same event and are not combined.
- Only run one download at a time for each data folder.
- The total number of reports and the openFDA data version must stay the same
  during a month's download. Other changes may not be detected.
- The browser checks used Microsoft Edge only.

## Future improvements

- Download and review real data, then measure performance again.
- Publish the website and add automated tests on GitHub.
- Compare different rules for finding increases.
- Update old months when openFDA publishes changes.
- Prevent two downloads from using the same folder at the same time.

## Data source

openFDA states that its data is in the public domain (CC0) unless otherwise noted.
Read its [terms](https://open.fda.gov/terms/) and
[license](https://open.fda.gov/license/). This project is not endorsed by the FDA.

More information: [technical documentation (Spanish)](docs/DOCUMENTACION_TECNICA.md)
