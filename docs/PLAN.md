# Build plan

The plan this project was built from. It is kept as written, so the figures in section 1 are the
early trial figures that shaped the design. For measured results see `reports/evaluation.md`, and for
decisions made along the way see section 8 of `context.md`.

## 1. What was known at the start

These facts were checked on 22 December 2026. Re-check each one in Task 2.

### 1.1 Data facts
- **Full hourly history:** `https://github.com/Vonter/india-cpcb-aqi/releases/latest/download/cpcb-hourly-air-quality.parquet`. About 1.16 GB, 42.8 million rows, 2009 to 16 Dec 2026.
- **Recent file:** `https://raw.githubusercontent.com/Vonter/india-cpcb-aqi/main/data/latest-air-quality.parquet`. About 17 MB, 15-minute readings, last 7 days, 589 stations. It was about 5 days behind when checked, so the app is **regularly updated, not live**. Never call it "live" or "real time".
- **Columns:** `Station ID`, `State`, `City`, `Station Name`, `Timestamp`, `PM2.5 (µg/m³)`, `PM10 (µg/m³)`, other gases, `WS (m/s)`, `WD (deg)`, `RH (%)`, `AT (°C)`, `SR (W/mt2)` and more.
- **No coordinates** in this source. Get them from `GET https://airquality.xkdr.org/v1/stations` with a free key, joined on the station id (`site_103` style in both).
- **Coverage in the recent file:** 22 cities have 5 or more stations. Delhi has 59, Mumbai 25, Hyderabad 14, Bengaluru 11.

### 1.2 Traps
1. **The timezone label is wrong.** `Timestamp` is marked UTC, but sunlight peaks at 12:00 and temperature at 14:00, so the values are really Indian time. Remove the UTC label and attach `Asia/Kolkata`. **Do not convert**, or everything moves by 5.5 hours.
2. PM2.5 contains sentinel-like values such as 999.99. Treat values `<= 0` or `>= 985` as invalid.
3. Never load the full history without choosing columns and filtering rows. It won't fit comfortably in memory.
4. The package must not be called `watchdog`: Streamlit depends on a library with that name. Use **`aqwatch`**.

### 1.3 Trial results that shaped the design
A quick trial on real 2026 PM2.5 in 8 cities, with readings artificially lowered:

| Method | 30% too low for 3 days (AUC) | 50% too low for 3 days (AUC) |
|---|---|---|
| Fixed gap from city median | 0.82 | 0.95 |
| **Adaptive gap (station's own last 30 days)** | **0.90** | **0.98** |

- For a 30% drop, the adaptive method caught 51% of faults at a 5% false-alarm rate. With scaling by each station's normal variation it caught 58%, and 24% at a 1% rate.
- A gradient-boosted model barely beat the city median at predicting readings (Delhi average error 24.4 against 25.6 µg/m³) and lost in some cities.

**Lessons:** the adaptive gap is the core of the project, not a large model. Small faults are hard to catch, so say that openly. These are trial figures: rebuild all results from this repo and never copy these into the README.

## 2. Design

### 2.1 Scope
**In:** PM2.5 and PM10; every city with at least 5 stations; six problem types; a tested evaluation; a public app; automatic refresh.
**Out:** forecasting AQI, health advice, other gases, alerts by email or SMS, user accounts. List these as non-goals. They are not unfinished work.

### 2.2 Problem types

| Code | Meaning | How it's found |
|---|---|---|
| `OFFLINE` | No valid reading in the latest 12 hours or more | Rule |
| `STUCK` | Same value for 6 or more hours in a row | Rule |
| `IMPOSSIBLE` | Out of range, or PM2.5 above PM10 by more than 10% for 3 or more hours | Rule |
| `SPIKE` | One or two hours far from both the station's own and its neighbours' readings | Rule on residual |
| `LOW` | Reads too low compared with neighbours | Adaptive gap |
| `HIGH` | Reads too high compared with neighbours (may be real pollution) | Adaptive gap |

### 2.3 Core method
For station *s* at hour *t*, for one pollutant:

1. `y = log1p(reading)`.
2. `e` = weighted median of `y` across the **other** stations in the same city. Weight `= 1 / (distance_km + 2)`. Needs at least 3 reporting neighbours, otherwise missing. A station without coordinates gets that city's median weight.
3. `r = y - e` (the gap).
4. `B` = median of `r` over the 30 days **before** the window (needs 240 hours). This is the normal gap.
5. `H` = median of `r` in the window (needs 80% of hours). Windows: 24, 72 and 168 hours.
6. `dev = H - B`. `scale = max(0.05, 1.4826 * median(|dev|))` over the previous 120 days (needs 30 days).
7. `z = dev / scale`. Strongly negative means `LOW`; strongly positive means `HIGH`.
8. Expected reading shown to users: `expm1(e + B)`.

**No peeking:** every value at time *t* uses only data up to *t*.

**Long faults:** after 30 days a fault would become the new "normal". So freeze `B` while an alert is open, and also compare the 30-day median gap with the previous 180-day one.

**City-wide events:** on Diwali or in a dust storm all stations move together, so `r` barely changes and no flag should appear. Test this.

### 2.4 Status
- `PROBABLY FAULTY`: a rule fault, or `z` beyond the 1% false-alarm threshold.
- `NEEDS CHECKING`: `z` beyond the 5% threshold, or `SPIKE`. `HIGH` never goes above this level.
- `OK`, `OFFLINE`, or `NOT ENOUGH DATA`.

Choose thresholds on validation data only. Store them in `config/settings.toml`.

### 2.5 Flow

```
full history ──> clean ──> gaps & features ──> fault tests ──> reports/
                                 │
recent file ──> clean ──> join to last 210 days ──> detector ──> release files ──> web app
                (scheduled job)
```

### 2.6 Stack
Python 3.12, pandas, pyarrow, numpy, scikit-learn, requests, Streamlit, Plotly, pytest, ruff. Pin versions. `requirements.txt` holds only what the app needs; `requirements-dev.txt` adds the rest. Development is on Windows, so use `pathlib` and give PowerShell commands in the docs.

### 2.7 File map

```
context.md                  project memory
README.md  LICENSE  DATA_LICENSE.md  CITATION.cff
requirements.txt  requirements-dev.txt  pyproject.toml  .gitignore  .env.example
config/settings.toml        cities, windows, thresholds, URLs, split dates
streamlit_app.py            app entry point
app_pages/                  overview.py  station.py  city.py  try_it.py  about.py
aqwatch/
  config.py                 load settings
  download.py               fetch files, retry, checksum, ETag
  clean.py                  schema, timezone, invalid values, hourly averages
  stations.py               coordinates and distance weights
  gaps.py                   steps 1 to 6 of 2.3
  rules.py                  OFFLINE, STUCK, IMPOSSIBLE, SPIKE
  detect.py                 z scores, status, alert episodes
  faults.py                 add artificial faults
  evaluate.py               metrics, splits, comparison
  explain.py                plain-English reason for each alert
  store.py                  read and write app data
  cli.py                    python -m aqwatch <command>
data/reference/stations.csv coordinates (committed)
data/raw/  data/processed/  (ignored by git)
data/live/status.json       last refresh details (committed)
reports/                    metrics JSON, tables, charts (committed)
docs/PLAN.md  docs/METHOD.md  docs/HOW_TO_EXPLAIN.md  docs/DEPLOY.md
tests/                      one test file per module, plus test_app.py
.github/workflows/          tests.yml  refresh.yml
```

**Commands:** `python -m aqwatch download | clean | features | evaluate | detect | refresh | check`

## 3. Build plan

Every task ends the same way: run `ruff check .` and `pytest -q`, update `context.md`, then commit.

### Phase 0: Set up

#### Task 0. Context, public plan, repo
- [x] Write this plan and `context.md`.
- [x] Add `.gitignore`, `LICENSE`, `DATA_LICENSE.md`, `CITATION.cff` and `.env.example` with `XKDR_API_KEY=`.
- [x] Create the environment, pinned requirements, `config/settings.toml` and `aqwatch/config.py`.

**Done when:** tests pass on a clean clone and `context.md` gives the next step.

### Phase 1: Data

#### Task 1. Download
`download_file(url: str, dest: Path, expected_min_bytes: int) -> DownloadResult` with fields `path`, `etag`, `bytes`, `skipped`.
- [x] Stream to a temporary file and rename it only on success. Three tries with waits. Skip if the ETag hasn't changed.
- [x] Tests, with a fake server: a broken download leaves no final file; an unchanged ETag skips; a file that is too small raises an error.

#### Task 2. Clean
`load_hourly(path, cities, start, end, pollutants) -> DataFrame` with columns `station_id, city, state, station_name, ts, pm25, pm10, ws, wd, rh`.
`to_hourly(df_15min) -> DataFrame` averages an hour only if it has at least 3 of 4 readings.
- [x] Read only the needed columns and rows.
- [x] Fix the timezone as in 1.2.
- [x] Set invalid values to missing and record how many in `reports/data_quality.json`.
- [x] `check` command: compare every fact in 1.1 with the current files and print differences.

```python
def test_timezone_is_relabelled_not_shifted():
    raw = make_raw("2026-01-01 12:00:00+00:00")
    assert str(clean(raw).ts.iloc[0]) == "2026-01-01 12:00:00+05:30"

def test_sun_peaks_at_midday(sample):          # small real sample in tests/data
    assert sunniest_hour(sample) in (11, 12, 13)

def test_invalid_values_become_missing():
    assert clean_values([0, -5, 985, 999.99, 60]).isna().tolist() == [True]*4 + [False]
```

#### Task 3. Stations and distances
`load_stations() -> DataFrame[station_id, lat, lon]`; `neighbour_weights(city_df) -> DataFrame` (square, zero diagonal).
- [x] Fetch coordinates once and commit `data/reference/stations.csv` with its source and date.
- [x] Reject coordinates outside India (lat 6 to 38, lon 68 to 98).
- [x] Tests: a known pair of points gives the right distance within 1%; a station is never its own neighbour; missing coordinates use the median weight.

#### Task 4. Explore
- [x] Make `reports/data_overview.md` with charts: stations per city, missing hours by year and city, the longest stuck runs, and one city-wide event across stations.
- [x] Write three plain findings, each backed by a number.

### Phase 2: Detector

#### Task 5. Gaps and features
`compute_gaps(wide, weights) -> DataFrame`; `compute_features(gaps, windows=(24, 72, 168)) -> DataFrame[station_id, ts, window, H, B, dev, scale, z, expected]`.

```python
def test_no_peeking():
    full = compute_features(gaps)
    cut  = compute_features(gaps.loc[:T])
    assert_frame_equal(at(full, T), at(cut, T))

def test_city_wide_event_is_not_flagged():
    z = z_after(multiply_all_stations(clean_city, 4.0, days=2))
    assert abs(z).max() < 3

def test_half_reading_is_strongly_negative():
    assert z_after(multiply_one(clean_city, "A", 0.5, days=3))["A"] < -3
```

#### Task 6. Rules
`check_offline`, `check_stuck`, `check_impossible`, `check_spike`. Each returns `DataFrame[station_id, start, end, code, evidence]`.
- [x] Tests for each: exactly at the limit triggers; one hour below doesn't. A missing hour breaks a stuck run. A spike shared by the whole city isn't a `SPIKE`.

#### Task 7. Alerts
`detect(readings, weights, settings) -> Alerts` with one row per episode: `station_id, code, status, start, end, severity, expected, actual`.
- [x] Join alerts of the same type less than 12 hours apart. Close one after 24 normal hours.
- [x] Freeze the normal gap while an alert is open. Add the 180-day comparison.
- [x] Test: a fault lasting 60 days is still open on day 60.
- [x] Test: a permanent real change, once confirmed by `accept_new_normal(station_id, date)` in settings, stops being flagged.

#### Task 8. Explanations
`explain(alert) -> str`. Example of the exact style:
> "Read about 45 µg/m³ while its neighbours suggest about 92. This gap started on 3 Dec and is unusual for this station."
- [x] One template per problem type. `HIGH` always ends with "This could also be real pollution nearby."
- [x] Test every template for missing values and for words banned in the wording rules.

### Phase 3: Prove it works

#### Task 9. Artificial faults
`inject(series, kind, size, start, hours, seed) -> (series, label)`.

| Kind | Sizes |
|---|---|
| Reads low | 20%, 30%, 50% |
| Reads high | +30%, +50%, +100% |
| Slow drift | down to 50% over 14 days |
| Stuck | 6, 24, 72 hours |
| Spike | 5 times for 1 to 2 hours |
| Gone silent | 12, 48 hours |

- [x] Change real concentrations (µg/m³), not logs. Same seed, same result.

#### Task 10. Evaluation
**Time split:** build on 2023-01 to 2025-06, choose thresholds on 2025-07 to 2025-12, test on 2026.
**City split:** keep Kolkata, Jaipur and Pune completely out of building and threshold choice, then report them separately.

Compare:
1. Station's own usual level for that hour and month
2. Fixed gap from the city median
3. Adaptive gap
4. Adaptive gap, scaled (2.3)
5. The same with distance weights
6. A gradient-boosted classifier on all windows' features, trained with artificial faults

- [x] Report AUC, share caught at 1% and 5% false alarms, and hours until detection. Break down by city, fault type and size, and give 95% ranges by resampling stations.
- [x] **Choice rule:** use the simplest method whose validation AUC is within 0.01 of the best. Record the choice.
- [x] Run the test set **once**, after everything is fixed. Save `reports/metrics.json`, charts and `reports/evaluation.md`.
- [x] State the main weakness: "clean" periods probably contain real, unlabelled faults, so the true false-alarm rate is uncertain.
- [x] If the results are poor, say so plainly and explain where the tool is still useful. Don't change the test.

#### Task 11. Checks against the real world
- [x] Take the 30 strongest real alerts of 2026. Plot each with its neighbours and record a verdict (clear fault / possible / looks real) with a reason, in `reports/real_alerts_review.csv`. Report the share honestly, as a single reviewer's judgement.
- [x] Compare the neighbour estimate with US Embassy monitors where dates overlap. Those timestamps are UTC at half past: add 5:30, then match to the nearest hour. Report correlation and average gap.
- [x] Work out how much a city's average PM2.5 changes when flagged stations are left out. Show the biggest cases.

### Phase 4: Web app

#### Task 12. App data
`build_app_data(...)` writes `stations.parquet`, `recent.parquet` (last 90 days), `alerts.parquet` and `status.json`. All files together stay under 40 MB.
- [x] `store.py` loads from the GitHub release, falls back to a small bundled sample if the download fails, and shows a visible notice when it does.

#### Task 13. Pages
1. **Overview:** India map coloured by status, counts, "data up to <date>", list of the most serious problems, city filter.
2. **Station:** actual against expected chart, alert periods shaded, plain-English reasons, neighbour list.
3. **City:** all stations together, and the city average with and without flagged stations.
4. **Try it:** choose a station, add a fault with sliders (type, size, days) and watch the detector respond. This is the main demo.
5. **About:** the problem, method, results read from `reports/metrics.json`, limits, data credits, author.

- [x] Design: clean and calm, one accent colour, readable on a phone. Statuses use icon **and** text as well as colour. Avoid default-looking layouts and filler text.
- [x] Cache data. First load under 10 seconds, page changes under 2 seconds, memory under 600 MB.
- [x] `tests/test_app.py` opens every page with Streamlit's `AppTest`, with no exceptions, including with empty data and with the release unavailable.
- [x] Look at every page yourself at 1280 px and 390 px wide. Fix anything cut off or unclear. Save screenshots to `docs/images/`.

### Phase 5: Automate and deploy

#### Task 14. Refresh job
`refresh.yml` runs daily and by hand.
- [x] Stop early if the upstream ETag hasn't changed.
- [x] Join new hours to the stored last 210 days. If there's a gap between stored and new data, rebuild that part from the full history file.
- [x] Check the new files (row counts, dates, station count not down more than 30%) **before** replacing the old ones. On failure keep the old data and fail visibly.
- [x] Upload to a release named `app-data`, then commit `data/live/status.json`.
- [x] Give the job only `contents: write`. Tests: running twice gives the same result; a bad file never replaces a good one.

#### Task 15. Continuous tests
- [x] `tests.yml` runs ruff and pytest on each push, on Ubuntu and Windows.

#### Task 16. Publish
- [x] Create the public repo `air-quality-watchdog`, push, and check that the git history holds no secrets.
- [ ] Deploy on Streamlit Community Cloud (free; entry point `streamlit_app.py`, Python 3.12).
- [x] Apps there sleep after 12 hours without visitors, and a visitor can wake them with one click. Say this in the README.
- [ ] Open the public URL in a private window. Test every page, the refresh job, and a phone-size screen. Record the URL in `context.md` and the README.

### Phase 6: Make it presentable

#### Task 17. Documents
- [x] `README.md`: one-sentence summary, live link, screenshot, the problem, how it works (diagram), results table built from `reports/`, how to run it, limits, credits.
- [x] `docs/METHOD.md`: the full method with a worked example using real numbers.
- [x] `docs/HOW_TO_EXPLAIN.md`: a 30-second version, a 2-minute version, and clear answers to 12 likely questions, such as "How do you know it's a fault and not real pollution?" and "Why not deep learning?"
- [x] `docs/DEPLOY.md`: deploy, refresh, roll back, and fix common failures.

#### Task 18. Final check
- [ ] Clone into a new folder and follow the README exactly. Fix anything that doesn't work.
- [ ] Search the repo for leftovers and dead links. There must be none.
- [ ] Confirm that every number shown matches `reports/`.
- [ ] Tag `v1.0.0`.

## 4. Likely problems, and what should happen

| Situation | Expected behaviour | Test in |
|---|---|---|
| Upstream file is late, moved or changes columns | Keep old data, show its date, fail with a clear message | Task 14 |
| Fewer than 3 neighbours reporting | `NOT ENOUGH DATA`, never a guess | Task 5 |
| Most stations in a city fail together | Show `NOT ENOUGH DATA` with a city-level warning | Task 7 |
| New station with little history | `NOT ENOUGH DATA` until 30 days of scale history exist; rule checks still run | Task 5 |
| Station renamed or moved | Match by station id; a move over 1 km restarts its history | Task 3 |
