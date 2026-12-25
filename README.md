
# Data Analyst

Drop in **any** CSV or Excel file and get a finished analysis without choosing a single chart. Sales files get what changed, why, where profit is lost,
which customers to call and what to do next. Every other table (staff, survey, marks, medical, cars) gets its main findings, what the outcome is linked to,
and a warning where the overall average misleads. English and ગુજરાતી, phone and desktop.

![Report](docs/report.png)

**Live demo:** `https://akbarimeet.github.io/data-analyst/?demo` (opens the finished report on sample data)
**Case study:** [CASE_STUDY.md](CASE_STUDY.md) · **SQL:** [sql/analysis.sql](sql/analysis.sql)

## From first step to last

The report follows the order an analyst works in, and every step is filled in automatically:

1. **Question** · what is being asked
2. **Data** · rows, columns, period, what each column is used for
3. **Cleaning** · what was fixed, what was left for you to decide, quality before and after
4. **Overview** · every column at a glance, where the total comes from
5. **Analysis** · trend, reasons, links, segments, tests
6. **Conclusion** · the findings in a few lines, with their limits
7. **What to do next** · actions with evidence, and estimated yearly profit for sales data

## What it does

| Tab | |
|---|---|
| **Analyst Report** | Headline in one sentence, KPIs, ranked actions in rupees per year, trend with unusual months, reason for the change, price / quantity / mix split, loss-making segments and discount curve, returns, customer groups and retention, ABC analysis. Download as a web page or print to PDF. |
| **Analyst Report, any other data** | Picks the outcome column itself (or you choose what to explain), ranks what it is linked to, shows the best and worst combination of two conditions, finds links that reverse inside groups (Simpson's paradox), flags impossible values, and profiles every column. |
| **Explore** | Ask in English, Gujarati or Gujarati in Latin letters (`kaya city ma sauthi vadhu sales che?`), drill-down tree, pivot table with shading. |
| **Data** | Several files or sheets at once. Skips title rows, removes Total rows, stacks monthly sheets, joins lookup lists by key, reads `Rs. 1,200/-`, `5.4 lakh`, NA, month/day dates and any separator. Every automatic step is listed in the report. |
| **Cleaning** | Duplicates, spaces, capitals, possible typos, blanks. Every step can be undone. |
| **Charts** | 19 chart types, dashboard with slicers and cross-filtering, dates grouped by week / month / quarter / year. |
| **ƒx Measures** | DAX-style formulas (61 functions) with time intelligence: `TOTALYTD` (including April-March years), `SAMEPERIODLASTYEAR`, `DATEADD`, `PREVIOUSMONTH`, `DATESINPERIOD`, `RANKX`. |
| **Python** | FastAPI backend: statistical tests, ETS forecast, SQL, file merge, import from Google Sheets, JSON APIs, PostgreSQL and MySQL. |

Everything except the Python tab runs in the browser; the data is not uploaded anywhere.

![Any data](docs/any-data.png)

*The public Palmer penguins data: overall, deeper bills go with lighter birds; inside each species it is the opposite. The report leads with that.*

## Next to Power BI

| Better here | Better in Power BI |
|---|---|
| Full written report straight after upload, no model or visuals to build first | Hundreds of millions of rows; this app is comfortable up to about 100,000 |
| "Main reason" is named only if it passes a shuffle test | Scheduled refresh and live connections to company systems |
| Actions with estimated yearly profit and stated assumptions | Sharing with permissions, row-level security, audit |
| Questions in Gujarati; works on a phone browser without an account | Full DAX, many-to-many models, large library of visuals |

It is a portfolio project, not a replacement for a company BI platform.

## Run it

```bash
# browser only
open frontend/index.html

# with the Python tab
cd backend && pip install -r requirements.txt && uvicorn main:app --reload     # http://localhost:8000
```

**Publish the demo for free:** push to GitHub, then *Settings → Pages → Source: GitHub Actions*. The workflow in
`.github/workflows/ci.yml` runs the tests and publishes `frontend/`. For the Python tab use Render (*New → Blueprint*, reads `render.yaml`).

## Tests

```bash
pip install -r backend/requirements.txt -r tests/requirements-dev.txt
pytest -q          # 46 tests; the JavaScript and cross-check tests need Node.js, 6 browser tests need Playwright and openpyxl
```

* `tests/test_crosscheck.py` recomputes the report with pandas, SciPy and `sql/analysis.sql`.
* `tests/test_discover.py` compares the pattern finder with SciPy and checks that random tables give almost no findings.
* `tests/test_browser.py` loads messy Excel and CSV files in a real browser set to Indian time.
* `tests/analyst.test.js` checks that the planted problems are found, and that shuffled data does **not** produce a "main reason" more often than it should.
* `tests/formula.test.js` covers the formula engine, `tests/test_api.py` the backend and its security limits.

## How the analysis works

* **Period:** last three full months against the same months last year when there is enough history; an unfinished month is left out.
* **Reason:** each segment is compared with everything else, on money and on number of rows; significance comes from up to 99 shuffles of whole orders (fewer on large files).
* **Price / quantity / mix** and **margin rate / mix** splits add up exactly to the total change.
* **Unusual months** are measured against neighbouring months and the same month in other years.
* **Forecast:** five models, rolling back-test, lowest error wins; the error is shown next to the forecast.
* **Averages, not sums,** for salaries, marks, ratings and similar columns.
* **Any other table:** every pair of columns gets the test that fits (Spearman, Kruskal-Wallis, chi-square), all strengths are on one 0-1 scale, and the
  Benjamini-Hochberg rule limits lucky finds to about 5%. Columns that are copies or parts of each other are not reported as findings.
* **Duplicates** are removed only when an ID column shows that a row is a repeat; otherwise two identical rows may be two people.
* A wrongly recognised column can be changed at the bottom of the report.

## How often is it wrong?

`tests/quality.test.js` measures this on simulated data where the truth is known:

| | Measured |
|---|---|
| A "main reason" named although nothing happened | about 3% |
| A normal month called unusual (3-year series) | 3% of series |
| A month at half its level is found | 86% |
| Forecast error, stated and real | 9.2% and 9.3% |
| 80% forecast band contains the real value | 84% |
| A column that only copies the real cause is recognised as such | 98% |
| Best small group: overstated by the raw data, after correction | 10.5 and 2.1 points |

It also shows its doubts: sales columns with unclear names are marked as a guess (or found by arithmetic, quantity × price), dates that can be read two
ways are flagged with a button to switch, and money columns that do not agree with each other are counted.

What no program can do from a table alone: prove a cause, or know facts that are not in the data.

## Files

```
frontend/index.html      the whole browser app: formula engine, analyst engine, pattern finder, sample data, interface
backend/                 FastAPI service
sql/analysis.sql         the case study in SQL
data/                    orders, customers, products (star schema) and sales_messy.csv for the cleaning step
tools/                   run the analysis or export the data from the command line
tests/                   all tests
```

## Security

* Uploaded data is kept in memory only (last 20 datasets, 50 MB) and never written to disk.
* SQL and database import accept a single read-only `SELECT`; SQL is stopped after 10 seconds.
* The importers refuse private network addresses. Keys and passwords are used once and not stored.
* For a public server set `DATAWISE_PASSWORD` (login on every `/api/*` call, 5 wrong tries lock an address for 5 minutes) and `DISABLE_DB_IMPORT=1`.
  `DATAWISE_SECRET` sets a separate signing key; `ALLOW_PRIVATE_URLS=1` is for local testing only.
  
