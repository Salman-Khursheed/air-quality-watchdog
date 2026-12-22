# Data licence and credits

The code in this repository is under the MIT licence (see `LICENSE`). The data is not.

## Data published by this project

The processed files this project publishes (the files in the `app-data` release, the sample in
`data/sample/`, the test sample in `tests/data/` and the tables in `reports/`) are a derived
database. They are made available under the
[Open Database License (ODbL) 1.0](https://opendatacommons.org/licenses/odbl/1-0/).
If you use them publicly, credit the sources below and keep any database you derive from them
under the same licence.

## Sources

| Source | Used for | Licence |
|---|---|---|
| [Vonter/india-cpcb-aqi](https://github.com/Vonter/india-cpcb-aqi) | All station readings | [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) |
| [India Air Quality Database, XKDR Forum](https://airquality.xkdr.org) | Station coordinates and the US Embassy comparison | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |

- Readings were originally published by the Central Pollution Control Board (CPCB), Continuous
  Ambient Air Quality Monitoring network.
- Patnaik, A. (2026). *India Air Quality Database*. XKDR Forum.
  [doi:10.5281/zenodo.24869180](https://doi.org/10.5281/zenodo.24869180)
- US Embassy and consulate readings come from the US Department of State via AirNow.

## Changes made to the source data

Timestamps were relabelled as Indian time, out-of-range values were removed, 15-minute readings
were averaged to hours, and only cities with at least five stations were kept. The expected values
and alerts are calculated by this project and are not part of the source data.
