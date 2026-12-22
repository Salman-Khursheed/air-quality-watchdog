"""City: all stations together, and the average with and without flagged ones."""

import pandas as pd
import streamlit as st

from aqwatch import ui
from aqwatch.averages import city_average_effect
from aqwatch.clean import to_wide

data = ui.begin("City", "All stations of one city, and what flagged ones do to its average.")
names = ui.labels(data.stations)
a, b = st.columns([2, 3], vertical_alignment="bottom")
with a:
    city = ui.city_choice(data)
with b:
    pollutant = ui.pollutant_choice()
name = ui.NAMES[pollutant]
stations = data.stations[data.stations["city"] == city].set_index("station_id")
if warned := data.status["warnings"].get(city, {}).get(pollutant):
    st.info(f"{warned} So no single station can be judged for now.", icon=":material/info:")

mine = data.recent[data.recent["station_id"].isin(stations.index)]
wide = to_wide(mine, pollutant).dropna(axis=1, how="all") if len(mine) else pd.DataFrame()
if wide.empty:
    st.markdown(f"No {name} readings here in the last 90 days.")
    st.stop()

alerts = data.alerts[(data.alerts["city"] == city) & (data.alerts["pollutant"] == pollutant)]
faulty = alerts[alerts["status"] == "PROBABLY FAULTY"]
effect = city_average_effect(wide, faulty)
effect = effect[(effect["stations"] - effect["flagged"]) >= 3]
if len(effect):
    last = effect.iloc[-1]
    change = 100 * (last["kept"] / last["all"] - 1)
    one, two, three = st.columns(3)
    one.metric(f"Average on {ui.when(effect.index[-1])}", f"{last['all']:.0f} µg/m³")
    two.metric("Without flagged stations", f"{last['kept']:.0f} µg/m³", f"{change:+.0f}%",
               delta_color="off", delta_arrow="off")  # fmt: skip
    three.metric("Flagged that day", f"{last['flagged']:.0f} of {last['stations']:.0f}",
                 help="Stations that were probably faulty for half of the day or more")  # fmt: skip

st.subheader("Every station, daily average", anchor=False)
pick = st.selectbox("Highlight a station", sorted(wide.columns, key=names.get), index=None,
                    format_func=names.get, placeholder="Choose one")  # fmt: skip
day = wide.resample("D").mean().where(wide.resample("D").count() >= 12)
f = ui.figure(400)
for s in day.columns:
    if s != pick:
        f.add_scatter(x=day.index, y=day[s], mode="lines", line={"color": ui.CONTEXT, "width": 1},
                      text=[names[s]] * len(day), showlegend=False,
                      hovertemplate="%{text}: %{y:.0f}<extra></extra>")  # fmt: skip
ui.line(f, day.median(axis=1), "City median", ui.INK)
if pick:
    ui.line(f, day[pick], names[pick], ui.ACCENT, width=3)
f.update_layout(hovermode="closest")
ui.show(f, f"Daily average {name} at every station in {city}")
st.caption(f"{name} in µg/m³. Each grey line is one station.")

if len(effect):
    st.subheader("City average, with and without flagged stations", anchor=False)
    f = ui.figure(300)
    ui.line(f, effect["all"], "All stations", ui.SECOND, dash="dot")
    ui.line(f, effect["kept"], "Without flagged stations", ui.ACCENT)
    ui.show(f, f"Average {name} in {city} with and without flagged stations")
    st.caption(
        f"{name} in µg/m³. Leaves out stations that were probably faulty for half of a day or more. "
        "High readings stay in, because they may be real, so this mostly raises the average."
    )

st.subheader("Stations", anchor=False)
order = {s: n for n, s in enumerate(ui.STATUSES)}
listed = stations.sort_values(f"status_{pollutant}", key=lambda s: s.map(order))
latest = wide.iloc[-72:].median()
st.dataframe(
    pd.DataFrame({
        "Station": [names[i] for i in listed.index],
        "Status": [ui.STATUSES[s][0] for s in listed[f"status_{pollutant}"]],
        f"{name}, median of 3 days": latest.reindex(listed.index).round().to_numpy(),
    }), hide_index=True, height=min(38 + 35 * len(listed), 460),
)  # fmt: skip
