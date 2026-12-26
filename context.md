# Context: Air Quality Sensor Watchdog
Last updated: 2026-12-26 11:30 IST | Current phase: 6 | Status: finished, version 1.0.0

## 1. What this is
**Problem:** India's public air-quality stations sometimes report readings that cannot be trusted, and nobody marks which ones.
**Users:** people who use the readings: residents, reporters, researchers, station operators.
**Goal:** a public web app that finds PM2.5 and PM10 stations whose readings need checking, says why, and shows with numbers how well it does so.
**One line:** compare each station with its neighbours, learn what gap between them is normal, and raise a flag when that gap changes.
**Non-goals:** forecasting AQI, health advice, other gases, email or SMS alerts, user accounts.

## 2. Where things stand
- Done: all tasks of `docs/PLAN.md`, 0 to 18. The app is online at https://air-quality-watchdog.streamlit.app. Version `v1.0.0`.
- In progress: nothing.
- Next exact step: none is needed. If the schedule was paused, enable it with `gh workflow enable refresh.yml`.

Finish list, checked on 2026-12-26:

| Requirement | Result |
|---|---|
| Public link works in a private window and on a phone | Yes. All five pages in a clean browser without a sign-in, at 1280 px and at an emulated phone size of 390 px. Not tried on a physical phone |
| All tests pass on Windows and Ubuntu | Yes, workflow "Tests" |
| A scheduled refresh has succeeded at least once | Yes, on 23, 24 and 25 December 2026. Each found the source unchanged and stopped, as it should. The two runs by hand on 22 December covered the publishing step (first run) and the early stop (second run) |
| Results cover time, unseen cities and every fault type, with ranges | Yes, `reports/evaluation.md` |
| Six methods compared and the choice explained | Yes, `reports/evaluation.md` and section 8 |
| 30 real alerts reviewed | Yes, `reports/real_alerts_review.csv`, one reviewer |
| Every page handles missing data | Yes, `tests/test_app.py` |
| Data sources and licences credited | Yes, README, `DATA_LICENSE.md`, About page |
| Only the author's name, only where allowed; nothing forbidden in files or history | Yes. Elsewhere it appears only inside the repository's web address |
| This file lets a newcomer name the next step and run the app | Yes; the run steps were followed in a fresh clone |
| Nothing left for later | Yes |

## 3. How to run it
```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m streamlit run streamlit_app.py   # the app; uses the release or the bundled sample
.venv\Scripts\python -m pytest -q
.venv\Scripts\ruff check .
```
The app with files built on this machine: `$env:AQWATCH_DATA = "data/processed/app"` before starting it.

The whole pipeline, in order. Only the first five are needed for the app:
```powershell
.venv\Scripts\python -m aqwatch download            # 1.2 GB
.venv\Scripts\python -m aqwatch clean               # under a minute
.venv\Scripts\python -m aqwatch detect              # alerts since 2025, half a minute
.venv\Scripts\python -m aqwatch refresh             # files for the app
.venv\Scripts\python -m aqwatch sample              # the bundled sample, from those files
.venv\Scripts\python -m aqwatch check               # source against the facts we rely on
.venv\Scripts\python -m aqwatch explore             # reports/data_overview.md
.venv\Scripts\python -m aqwatch features            # every feature since 2026
.venv\Scripts\python -m aqwatch evaluate            # validation; `--test` scores the test period, already done once
.venv\Scripts\python -m aqwatch review              # real alerts, embassy monitors, city averages
.venv\Scripts\python -m aqwatch example             # worked example in docs/METHOD.md
.venv\Scripts\python -m aqwatch report              # reports/evaluation.md and the README table
```

## 4. File map
- `config/settings.toml`: every setting and threshold. `aqwatch/config.py` loads it and defines the folders.
- `aqwatch/download.py`: safe downloads (retry, size check, ETag). `aqwatch/clean.py`: columns, time label, invalid values, hourly averages.
- `aqwatch/stations.py`: coordinates, distances, weights, moved stations.
- `aqwatch/gaps.py`: the core method. `aqwatch/rules.py`: offline, stuck, impossible, spike. `aqwatch/detect.py`: alerts, freezing, status, city warnings. `aqwatch/explain.py`: the sentences.
- `aqwatch/faults.py`: artificial faults. `aqwatch/evaluate.py`: comparing methods and the test. `aqwatch/realworld.py`: checks against real alerts and monitors. `aqwatch/averages.py`: effect on city averages.
- `aqwatch/results.py`: measured numbers for reports and app. `aqwatch/report.py`, `aqwatch/charts.py`, `aqwatch/explore.py`, `aqwatch/example.py`: what is written to `reports/`.
- `aqwatch/pipeline.py`: the steps on the full history. `aqwatch/cli.py`: the command line.
- `aqwatch/store.py`: builds, checks, saves and loads the app's files. `aqwatch/refresh.py`: the daily update.
- `streamlit_app.py`, `app_pages/`, `aqwatch/ui.py`, `aqwatch/demo.py` (Try it): the app.
- `data/reference/stations.csv`: coordinates. `data/sample/`: Jaipur, Jodhpur and Kolkata, shown when the release cannot be read. `data/live/status.json`: summary of the latest refresh. `data/raw`, `data/processed`: not in git.
- `reports/`: every published number. `docs/`: method, how to explain it, deployment, build plan, screenshots.
- `.github/workflows/`: `tests.yml` (Ubuntu and Windows), `refresh.yml` (daily).

## 5. Data
- **Readings:** `Vonter/india-cpcb-aqi` (ODbL 1.0), originally CPCB. Hourly history 1.16 GB, 42.8 million rows, last day 2026-12-16. Recent file 17 MB, 15-minute readings for 7 days, 589 stations. It is not updated daily: in 2026 it changed on 7 January and 18 December.
- **Coordinates and embassy monitors:** India Air Quality Database, XKDR Forum (CC BY 4.0), fetched 2026-12-22 with the public demo key shown on their site.
- **Time rule:** the source labels Indian time as UTC. Swap the label for Asia/Kolkata, never convert.
- **Hour rule:** a stamp is the start of the hour. Averages of the 15-minute file match the history exactly.
- **Invalid:** values <= 0 or >= 985 are removed and marked in `pm25_bad` and `pm10_bad`.
- **Kept:** 22 cities with 5 or more stations, 245 stations, from 2022-06-01.
- **App files (release `app-data`, about 8 MB):** `stations`, `recent` (90 days), `alerts`, `history` (210 days), `tracks` (the detector's memory between runs), `status.json`.

## 6. Method
Full version with a worked example: `docs/METHOD.md`.
- gap = log(1 + own reading) - log(1 + median of the other stations). At least 3 neighbours.
- H = median gap of 72 h. B = median gap of the 30 days before. S = 1.4826 x median |H - B| of 120 days, at least 0.05. **z = (H - B) / S**.
- PM2.5 limits: below -2.11 or above 1.85 needs checking (5% of untouched validation readings pass each); below -3.81 probably faulty (1%). PM10: -2.01, 1.95, -3.35.
- A second comparison sets 30 days against the 180 before them, for drift. Limits of 1%: PM2.5 -3.59 and 3.46, PM10 -3.33 and 2.91.
- HIGH is never more than "needs checking".

## 7. Results
From `reports/metrics.json`, made on 2026-12-22 by `python -m aqwatch evaluate --test`. PM2.5, caught at the 5% limit, cities used for design / unseen cities:
- 20% low 31% / 27%, 30% low 52% / 50%, 50% low 86% / 86%, 50% high 67% / 66%, 100% high 90% / 90%, drift 72% / 71%, stuck and silent 100%, spike of 1 hour 77% / 80%.
- False alarms: low 4.7%, high 6.0% at the 5% limit; 0.9% and 1.4% at the 1% limit.
- 30 strongest real alerts (`reports/real_alerts_review.csv`): 12 clear faults, 9 possible, 9 look real. One reviewer's judgement.
- Embassy monitors: daily correlation 0.81 to 0.99, estimate lower than the monitor in all five cities.
- Public app: opens in 7 to 10 s in a new browser, page changes 0.4 to 1.1 s.
- App on this machine with the full data: first load 3.7 s, page changes up to 1.5 s, 364 MB of memory at most.

## 8. Decisions
| Date | Decision | Reason | Rejected |
|---|---|---|---|
| 2026-12-22 | Load history from 2022-06-01 | The 30, 120 and 180 day look-backs need data before the build period starts in 2023 | Loading everything since 2009 |
| 2026-12-22 | List the 22 cities in settings | Results stay comparable when a station joins or leaves | Working the list out on every run |
| 2026-12-22 | Apply the same invalid limits to PM10 | Many instruments stop at 1000, so values near it are not measurements | A separate PM10 limit |
| 2026-12-22 | Use method 4 (adaptive gap, scaled, 72 h) | Methods 3 and 4 tie on validation AUC (0.891, 0.892), so the "simplest within 0.01" rule points to 3. Method 4 catches more at fixed limits (30% low: 50% against 38%), and the status rules are written for z | Method 3; the classifier, no better overall |
| 2026-12-22 | Equal weights for all neighbours | Distance weights gave no gain (0.889 against 0.892) | Distance weights, now used only for the embassy comparison |
| 2026-12-22 | Train the classifier on random fault lengths | Trained on the test's lengths it only learned those lengths | Training on 72 hours only |
| 2026-12-22 | Limits of 5% and 1% are per direction | Low and high mean different things and need their own limits | One limit for both |
| 2026-12-22 | Freeze the normal gap only past the 1% limit | Weak evidence should not stop a station from learning | Freezing at 5% |
| 2026-12-22 | An open alert shows present readings, a finished one its worst three days | The last hours of a finished alert look normal and explain nothing | Always the last hours |
| 2026-12-22 | A rule alert counts as current for 24 hours | Matches the closing rule of the other alerts | Showing it only in its last hour |
| 2026-12-22 | City warning when over half is offline or disagreeing | There is nothing left to compare with | Judging stations anyway |
| 2026-12-22 | Out of range needs 3 hours, and is ignored when neighbours are very high too | Real smoke on Diwali night passes the instrument's limit | Flagging every such hour |
| 2026-12-22 | A spike must be 3 times and 50 µg/m³ away from both expected and own last day | In clean air a tripled reading means nothing | A ratio only |
| 2026-12-22 | Sample evaluation moments: build every 14 days, validation 2, test 3 | Enough cases in minutes; ranges come from stations, not moments | Every hour |
| 2026-12-22 | A station moved over 1 km drops its earlier readings | Its old gap belongs to another place | Keeping them |
| 2026-12-22 | Refresh carries on from saved alerts and recomputes only new hours | Running twice gives the same result | Recomputing 210 days, which changes old alerts |
| 2026-12-22 | "Try it" offers only stations that are OK, and says when one was already near the limit | Otherwise the added fault gets credit for an old one | Offering all stations |

## 9. Known issues and limits
- The source publishes at irregular times, months apart. The app says so when its readings are over 7 days old. GitHub pauses the schedule after 60 days without a commit; enable it again on the Actions page.
- Nobody has marked which past readings were faulty, so the true false-alarm rate is unknown.
- Small faults and faults of a day or less are often missed.
- When a station recovers from a long fault, its return to normal can be flagged too. A station that changed twice can show a LOW and a HIGH alert together; the app explains this.
- 21 stations in the recent file have no coordinates, 5 of them in our cities. They are judged but not on the map.
- The embassy coordinates for New Delhi are approximate.
- Greater Noida is not in the test results: none of its stations has readings from the build period.

## 10. Deployment
Repository: https://github.com/Salman-Khursheed/air-quality-watchdog (public). Data: its release `app-data`. Refresh: daily at 03:17 UTC; GitHub starts it about 7 hours late; the first three scheduled runs succeeded. App: https://air-quality-watchdog.streamlit.app, Streamlit Community Cloud, Python 3.12, deployed 2026-12-22, updates on every push to `main`. No secrets are needed. Steps, going back and repairs: `docs/DEPLOY.md`.

## 11. Working rules
- The author's name appears only in LICENSE, README, CITATION.cff, the About page and git. Credit data sources always, and no tools.
- Finish each task fully: test, code, docs, this file, commit. No leftovers.
- Every published number comes from a file in `reports/` made by a command here.
- Report weak results honestly. Never tune on the test period.
- Say a station "needs checking" or "is probably faulty". Never suggest that anyone altered data. A high reading may be real pollution, and we say so.
- Not health advice and not an official source.

## 12. Change log
- 2026-12-26: first scheduled refreshes confirmed. The app and documents no longer say the data is updated daily, and old readings get a notice.
- 2026-12-22: repository, app data and app published.
- 2026-12-22: web app, daily refresh, workflows and documents.
- 2026-12-22: six methods compared, test period scored once, 30 real alerts reviewed.
- 2026-12-22: project started; data layer and detector built.
