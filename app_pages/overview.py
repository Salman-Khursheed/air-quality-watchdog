"""Overview: which stations need checking."""

import plotly.graph_objects as go
import streamlit as st

from aqwatch import ui
from aqwatch.explain import CODES

data = ui.begin(
    "Can this air-quality reading be trusted?",
    "Every station is compared with its neighbours. When the gap between them changes, or a "
    "sensor sticks or falls silent, it is flagged here with the reason.",
)
stations, names = data.stations, ui.labels(data.stations)

left, right = st.columns([1, 2], vertical_alignment="bottom")
with left:
    pollutant = ui.pollutant_choice()
with right:
    city = st.selectbox("City", ["All cities", *sorted(stations["city"].unique())])
if city != "All cities":
    stations = stations[stations["city"] == city]
state = stations[f"status_{pollutant}"]

st.caption(
    f"{ui.NAMES[pollutant]}, data up to {ui.when(data.status['data_up_to'])}. "
    "The source is checked once a day for newer readings."
)
with st.container(horizontal=True):
    for status, (label, icon, colour, _, meaning) in ui.STATUSES.items():
        st.metric(f":{colour}[{icon}] {label}", int((state == status).sum()), help=meaning,
                  width=165)  # fmt: skip

warned = {c: w[pollutant] for c, w in data.status["warnings"].items() if pollutant in w}
shown = {c: w for c, w in warned.items() if city in ("All cities", c)}
if shown:
    same = {}
    for name, words in shown.items():
        words = words[0].lower() + words[1:].replace("in this city", "there")
        same.setdefault(words, []).append(name)
    st.info(
        "  \n".join(f"**{', '.join(cities)}:** {w} Single stations there "
                    "cannot be judged for now." for w, cities in same.items()),
        icon=":material/info:",
    )  # fmt: skip

placed = stations.dropna(subset=["lat", "lon"])
problems = ui.current_problems(data, pollutant)
problems = problems[problems["station_id"].isin(stations["station_id"])]
map_side, list_side = st.columns([5, 4], gap="large")
with map_side:
    st.subheader("Where they are", anchor=False)
    f = go.Figure()
    for status in reversed(ui.STATUSES):  # the most serious are drawn last, on top
        part = placed[placed[f"status_{pollutant}"] == status]
        label, _, _, colour, _ = ui.STATUSES[status]
        why = [CODES.get(c, "") for c in part[f"code_{pollutant}"]]
        f.add_scattermap(
            lat=part["lat"], lon=part["lon"], name=label, mode="markers",
            marker={"color": colour, "opacity": 0.9,
                    "size": 13 if status in ("PROBABLY FAULTY", "NEEDS CHECKING") else 9},
            customdata=[[names[i], c, w] for i, c, w in
                        zip(part["station_id"], part["city"], why, strict=True)],
            hovertemplate="<b>%{customdata[0]}</b>, %{customdata[1]}<br>" + label
            + "<br>%{customdata[2]}<extra></extra>",
        )  # fmt: skip
    if len(placed):
        lat, lon = placed["lat"], placed["lon"]
        span = max(lat.max() - lat.min(), lon.max() - lon.min(), 0.05)
        zoom = 3.4 if span > 8 else 9.2 if span < 0.6 else 7.5
        center = {"lat": (lat.max() + lat.min()) / 2, "lon": (lon.max() + lon.min()) / 2}
    else:
        zoom, center = 3.4, {"lat": 22, "lon": 80}
    f.update_layout(
        map={"style": "carto-positron", "zoom": zoom, "center": center}, height=500,
        margin={"l": 0, "r": 0, "t": 0, "b": 0}, paper_bgcolor=ui.SURFACE,
        font={"family": ui.FONT, "color": ui.INK, "size": 14}, uirevision=city,
        legend={"orientation": "h", "y": -0.02, "yanchor": "top", "x": 0,
                "traceorder": "reversed"},
    )  # fmt: skip
    ui.show(f, "Map of stations coloured by status", key="map")
    if hidden := len(stations) - len(placed):
        st.caption(f"{hidden} stations without known coordinates are not on the map.")

with list_side:
    st.subheader("Most serious now", anchor=False)
    if problems.empty:
        st.markdown("No station here needs checking at the moment.")
    for a in problems.drop_duplicates("station_id").head(5).to_dict("records"):
        with st.container(border=True, gap="xsmall"):
            st.markdown(f"**{names[a['station_id']]}**, {a['city']}  {ui.badge_text(a['status'])}")
            st.markdown(ui.reason(a))
            ui.station_link(a["station_id"], "See the readings")

with st.expander("All stations as a table"):
    table = stations[["station_name", "city", f"status_{pollutant}", f"code_{pollutant}"]].copy()
    table.columns = ["Station", "City", "Status", "Reason"]
    table["Reason"] = table["Reason"].map(CODES).fillna("")
    rank = {ui.STATUSES[s][0]: n for n, s in enumerate(ui.STATUSES)}
    table["Status"] = table["Status"].map(lambda s: ui.STATUSES[s][0])
    st.dataframe(table.sort_values("Status", key=lambda s: s.map(rank)), hide_index=True)
