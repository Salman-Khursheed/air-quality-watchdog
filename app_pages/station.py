"""Station: actual against expected readings, and why it was flagged."""

import numpy as np
import pandas as pd
import streamlit as st

from aqwatch import ui
from aqwatch.explain import CODES
from aqwatch.stations import distance_km

data = ui.begin(
    "Station", "What one station read, and what its neighbours suggest it should have read."
)
stations = data.stations.set_index("station_id", drop=False)
names = ui.labels(data.stations)

asked = st.query_params.get("station")
if asked not in stations.index:
    worst = ui.current_problems(data, "pm25")
    asked = worst["station_id"].iloc[0] if len(worst) else stations.index[0]
a, b, c = st.columns([2, 3, 2], vertical_alignment="bottom")
with a:
    city = ui.city_choice(data, stations.loc[asked, "city"])
ids = sorted(stations.index[stations["city"] == city], key=names.get)
with b:
    station = st.selectbox("Station", ids, format_func=names.get,
                           index=ids.index(asked) if asked in ids else 0)  # fmt: skip
with c:
    pollutant = ui.pollutant_choice()
if st.query_params.get("station") not in (None, station):
    st.query_params["station"] = station
name = ui.NAMES[pollutant]

st.header(f"{names[station]}, {city}", anchor=False, divider="gray")
status = stations.loc[station, f"status_{pollutant}"]
ui.badge(status)
alerts = data.alerts[
    (data.alerts["station_id"] == station) & (data.alerts["pollutant"] == pollutant)
].sort_values("start", ascending=False)
current = alerts[alerts["open"]]
warned = data.status["warnings"].get(city, {}).get(pollutant)
if warned:
    st.info(f"{warned} So no single station can be judged for now.", icon=":material/info:")
if len(current):
    current = current.sort_values("status", key=lambda s: s != "PROBABLY FAULTY", kind="stable")
    if {"LOW", "HIGH"} <= set(current["code"]):
        st.markdown(
            "This station changed more than once. Each line below compares it with what was normal "
            "just before that change."
        )
    for row in current.to_dict("records"):
        st.markdown(ui.reason(row))
elif status == "OK":
    st.markdown("Moves with its neighbours as it usually does.")
elif status == "OFFLINE":
    st.markdown("Sent no valid reading in the last 210 days.")
else:
    st.markdown(
        f"There is not enough to compare: a station needs about a month of its own {name} "
        f"readings and at least {ui.neighbours_needed()} neighbours that report."
    )

mine = data.recent[data.recent["station_id"] == station].set_index("ts")
days = st.segmented_control("Period", [7, 30, 90], default=30, required=True,
                            format_func=lambda d: f"{d} days")  # fmt: skip
first = mine.index.max() - pd.Timedelta(days=days) if len(mine) else None
mine = mine[mine.index > first] if first is not None else mine
if mine[pollutant].notna().any():
    if days == 90:  # hourly lines are unreadable over three months
        mine = mine[[pollutant, f"expected_{pollutant}"]].resample("6h").median()
    f = ui.figure()
    ui.line(f, mine[f"expected_{pollutant}"], "Expected from neighbours", ui.SECOND, dash="dot")
    ui.line(f, mine[pollutant], "This station", ui.ACCENT)
    for r in alerts[alerts["end"] >= mine.index[0]].itertuples():
        ui.shade(f, max(r.start, mine.index[0]), r.end + pd.Timedelta(hours=1),
                 ui.MUTED if r.code == "OFFLINE" else ui.SECOND)  # fmt: skip
    top = np.nanpercentile(mine[[pollutant, f"expected_{pollutant}"]].to_numpy(float), 99.5)
    f.update_yaxes(range=[0, top * 1.15])
    ui.show(f, f"{name} at {names[station]}: actual and expected readings")
    st.caption(
        f"{name} in µg/m³, {'six-hour medians' if days == 90 else 'hourly'}. Shaded: orange for "
        "alerts, grey for silence."
    )
else:
    st.markdown(f"No {name} readings in this period.")

past, near = st.columns(2, gap="large")
with past:
    st.subheader("Earlier alerts", anchor=False)
    closed = alerts[~alerts["open"]]
    if closed.empty:
        st.markdown("None in the last 210 days.")
    for row in closed.head(6).to_dict("records"):
        st.markdown(ui.reason(row))
    if len(closed) > 6:
        with st.expander(f"All {len(closed)} earlier alerts"):
            st.dataframe(
                pd.DataFrame({
                    "Problem": closed["code"].map(CODES), "From": closed["start"].dt.date,
                    "To": closed["end"].dt.date, "Read": closed["actual"].round(),
                    "Expected": closed["expected"].round(),
                }), hide_index=True,
            )  # fmt: skip
with near:
    st.subheader("Neighbours", anchor=False)
    others = stations[(stations["city"] == city) & (stations.index != station)]
    here = stations.loc[station]
    km = distance_km(here["lat"], here["lon"], others["lat"].to_numpy(float),
                     others["lon"].to_numpy(float))  # fmt: skip
    r = data.recent[data.recent["ts"] > data.recent["ts"].max() - pd.Timedelta(days=3)]
    level = r[r["station_id"].isin(others.index)].groupby("station_id")[pollutant].median()
    table = pd.DataFrame({
        "Station": [names[i] for i in others.index], "km": km.round(1),
        "Median, 3 days": level.reindex(others.index).round().to_numpy(),
        "Status": [ui.STATUSES[s][0] for s in others[f"status_{pollutant}"]],
    }).sort_values("km")  # fmt: skip
    st.dataframe(
        table, hide_index=True, height=min(38 + 35 * len(table), 420),
        column_config={"km": st.column_config.NumberColumn(width=50, format="%.1f"),
                       "Median, 3 days": st.column_config.NumberColumn(width=95),
                       "Status": st.column_config.TextColumn(width=115)},
    )  # fmt: skip
    st.caption("Every station in the city counts equally as a neighbour.")
