# Context: Air Quality Sensor Watchdog
Last updated: 2026-12-22 13:00 IST | Current phase: 1 | Status: data is downloaded and cleaned; exploring comes next

## 1. What this is
**Problem:** India's public air-quality stations sometimes report readings that cannot be trusted, and nobody marks which ones.
**Users:** people who use the readings: residents, reporters, researchers, station operators.
**Goal:** a public web app that finds PM2.5 and PM10 stations whose readings need checking, says why, and shows with numbers how well it does so.
**One line:** compare each station with its neighbours, learn what gap between them is normal, and raise a flag when that gap changes.
**Non-goals:** forecasting AQI, health advice, other gases, email or SMS alerts, user accounts.

## 2. Where things stand
- Done: Task 0 (repo), Task 1 (download), Task 2 (clean, check), Task 3 (coordinates and weights).
- In progress: none.
- Next exact step: Task 4 in `docs/PLAN.md`, `reports/data_overview.md`.

## 3. How to run it
```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m aqwatch download   # 1.2 GB
.venv\Scripts\python -m aqwatch clean      # under a minute
.venv\Scripts\python -m aqwatch check
.venv\Scripts\python -m pytest -q
.venv\Scripts\ruff check .
```

## 4. File map
- `config/settings.toml`: every setting. `aqwatch/config.py` loads it and defines the folders.
- `aqwatch/download.py`: safe downloads (retry, size check, ETag).
- `aqwatch/clean.py`: columns, time label, invalid values, hourly averages.
- `aqwatch/stations.py`: coordinates, distances, neighbour weights.
- `aqwatch/pipeline.py`: the download, clean and check steps. `aqwatch/cli.py`: the command line.
- `data/reference/stations.csv`: coordinates (committed). `data/raw`, `data/processed`: not in git.
- `reports/`: every published number. `docs/PLAN.md`: the build plan.

## 5. Data
- **Readings:** `Vonter/india-cpcb-aqi` (ODbL 1.0), originally CPCB. Hourly history 1.16 GB, 42.8 million rows, last day 2026-12-16. Recent file 17 MB, 15-minute readings for 7 days, 589 stations, about 5 days behind.
- **Coordinates and embassy monitors:** India Air Quality Database, XKDR Forum (CC BY 4.0), fetched 2026-12-22 with the public demo key shown on their site.
- **Time rule:** the source labels Indian time as UTC. Swap the label for Asia/Kolkata, never convert.
- **Hour rule:** a stamp is the start of the hour. Averages of the 15-minute file match the history exactly.
- **Invalid:** values <= 0 or >= 985 are removed and marked in `pm25_bad` and `pm10_bad`.
- **Kept:** 22 cities with 5 or more stations, 245 stations, from 2022-06-01.

## 6. Method
See section 2.3 of `docs/PLAN.md`.

## 7. Results
None yet.

## 8. Decisions
| Date | Decision | Reason | Rejected |
|---|---|---|---|
| 2026-12-22 | Load history from 2022-06-01 | The 30, 120 and 180 day look-backs need data before the build period starts in 2023 | Loading everything since 2009 |
| 2026-12-22 | List the 22 cities in settings | Results stay comparable when a station joins or leaves | Working the list out on every run |
| 2026-12-22 | Apply the same invalid limits to PM10 | Many instruments stop at 1000, so values near it are not measurements | A separate PM10 limit |

## 9. Known issues and limits
- 21 stations in the recent file have no coordinates, 5 of them in our cities. They get their city's median weight.
- The embassy coordinates for New Delhi are approximate.

## 10. Deployment
Not deployed yet.

## 11. Working rules
- The author's name appears only in LICENSE, README, CITATION.cff, the About page and git. Credit data sources always, and no tools.
- Finish each task fully: test, code, docs, this file, commit. No leftovers.
- Every published number comes from a file in `reports/` made by a command here.
- Report weak results honestly. Never tune on the test period.
- Say a station "needs checking" or "is probably faulty". Never suggest that anyone altered data. A high reading may be real pollution, and we say so.
- Not health advice and not an official source.

## 12. Change log
- 2026-12-22: project started; data layer built.
