# Air Quality Sensor Watchdog

Finds air-quality stations in India whose readings need checking, and says why.

**Open the app: [air-quality-watchdog.streamlit.app](https://air-quality-watchdog.streamlit.app)**

![The overview page](docs/images/overview.png)

## The problem

Public air-quality stations sometimes send readings that cannot be right. A sensor sticks, clogs,
drifts or falls silent, but its readings are still published and still count in the city's average.
Nothing in the data says which ones they are.

## How it works

```mermaid
flowchart LR
    A[Hourly readings] --> B[Compare each station<br>with its neighbours]
    B --> C[Learn the usual gap<br>for that station]
    C --> D{Has the gap<br>changed?}
    D -- yes --> E[Needs checking or<br>probably faulty]
    D -- no --> F[OK]
    A --> G[Simple rules: offline,<br>stuck, impossible, spike]
    G --> E
```

A roadside station always reads higher than one in a park, so being different is not the problem. A
**change** in the difference is. On Diwali every station rises together and the gap hardly moves.

It covers PM2.5 and PM10 in 22 cities. The source is checked once a day, but it publishes new readings at
irregular times, sometimes months apart; the app shows the date of its readings. The full method, with a worked example, is in [docs/METHOD.md](docs/METHOD.md).

## How well it works

Nobody has marked which past readings were wrong, so faults were added on purpose to real 2026
readings. The test was run once, after every choice was fixed. Ranges are 95%.

<!-- results start -->
| Artificial fault added to 2026 PM2.5 data | Caught | Caught, unseen cities |
| --- | --- | --- |
| 20% too low, 3 days | 31% (28 to 34) | 27% (21 to 32) |
| 30% too low, 3 days | 52% (49 to 56) | 50% (40 to 59) |
| 50% too low, 3 days | 86% (83 to 88) | 86% (80 to 91) |
| 50% too high, 3 days | 67% (63 to 70) | 66% (57 to 74) |
| Slow drift to 50% too low, 14 days | 72% (68 to 75) | 71% (63 to 79) |
| Stuck on one value, 6 hours | 100% (100 to 100) | 100% (100 to 100) |
| Spike to 5 times, 1 hour | 77% (75 to 78) | 80% (76 to 83) |
| Silent, 12 hours | 100% (100 to 100) | 100% (100 to 100) |
<!-- results end -->

- **Large faults are found, small ones often are not.**
- **A flag is a reason to look, not proof.** Of the 30 strongest real alerts of 2026, one reviewer judged
  12 to be clear faults, 9 possible and 9 probably real readings.
- At the limit used here, about 5% of ordinary moments are flagged as low and 6% as high. Some of those
  are probably real faults, so the true rate of false alarms is not known.

Six methods were compared, including a learned classifier, which did not beat the simple one. All
numbers and charts are in [reports/evaluation.md](reports/evaluation.md).

## Run it

You need Python 3.12. The app works straight away with a small built-in sample or the published data:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m streamlit run streamlit_app.py
```

On Linux or macOS use `python3.12` and `.venv/bin/python`. To run the tests:

```powershell
.venv\Scripts\python -m pytest -q
```

To rebuild everything from the source data (a 1.2 GB download):

```powershell
.venv\Scripts\python -m aqwatch download
.venv\Scripts\python -m aqwatch clean
.venv\Scripts\python -m aqwatch detect
.venv\Scripts\python -m aqwatch refresh
```

`python -m aqwatch --help` lists every command, including those that made the reports.

## Limits

- Not health advice, and not an official source. For official readings see the
  [Central Pollution Control Board](https://cpcb.gov.in).
- A high reading may be real pollution nearby, so it is never called more than "needs checking".
- Faults that last a day or less, or change the reading by less than about a third, are often missed.
- It needs neighbours: cities with fewer than 5 stations are not covered.
- When a station recovers from a long fault, its return to normal can be flagged too.
- The free host puts the app to sleep after 12 hours without visitors. Anyone can wake it with one click.

## Credits

- **Readings:** Central Pollution Control Board (CPCB), collected by
  [Vonter/india-cpcb-aqi](https://github.com/Vonter/india-cpcb-aqi), ODbL 1.0.
- **Station coordinates and US Embassy readings:** Patnaik, A. (2026), *India Air Quality Database*, XKDR
  Forum, [doi:10.5281/zenodo.24869180](https://doi.org/10.5281/zenodo.24869180), from CPCB and the US
  Department of State via AirNow, CC BY 4.0.
- **Map:** © OpenStreetMap contributors, © CARTO.

The code is under the [MIT licence](LICENSE). The processed data is under the
[ODbL 1.0](DATA_LICENSE.md).

More: [how to explain it](docs/HOW_TO_EXPLAIN.md), [deploying and repairs](docs/DEPLOY.md),
[build plan](docs/PLAN.md), [project notes](context.md).

Made by Salman Khursheed.
