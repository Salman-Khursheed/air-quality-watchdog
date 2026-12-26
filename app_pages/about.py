"""About: the problem, the method, measured results, limits and credits."""

import plotly.graph_objects as go
import streamlit as st

from aqwatch import results, ui

ui.begin(
    "About",
    "India's public air-quality stations sometimes send readings that cannot be right, and nothing "
    "in the data says which ones. This site points them out and says why.",
)
st.info(
    "This is not health advice and not an official source. For official readings see the "
    "[Central Pollution Control Board](https://cpcb.gov.in).",
    icon=":material/info:",
)

st.header("How it works", anchor=False)
st.markdown("""
1. **Compare with neighbours.** For each hour, take the middle reading of the other stations in the
   same city.
2. **Learn the normal gap.** A roadside station always reads higher than one in a park. The usual
   gap over the last 30 days is normal for that station.
3. **Flag a change.** When the gap of the last three days is far from normal, compared with how much
   it usually varies, the station is flagged.
4. **Check the simple things.** Silent, stuck, impossible and spiking readings have their own rules.

On Diwali or in a dust storm every station rises together. The gap stays about the same, so a
shared rise is not flagged.
""")

metrics = results.load("metrics")
seen, unseen = (metrics["pm25"][g] for g in ("seen_cities", "unseen_cities"))
st.header("How well it works", anchor=False)
half, third = (results.caught_at_5(seen, f) for f in ("low_0.5_72h", "low_0.3_72h"))
st.markdown(
    f"Faults were added on purpose to real 2026 readings. Halved readings were caught in "
    f"**{results.pct(half['value'])}** of cases, but readings 30% too low only in "
    f"**{results.pct(third['value'])}**. Small faults often go unnoticed."
)
order = list(results.FAULTS)
f = ui.figure(680)
for group, colour, label, shift in ((seen, ui.ACCENT, "Cities used in design", 0.16),
                                    (unseen, ui.SECOND, "Cities never seen", -0.16)):  # fmt: skip
    got = [results.caught_at_5(group, k) for k in order]
    f.add_trace(go.Scatter(
        x=[100 * g["value"] for g in got], y=[len(order) - i + shift for i in range(len(order))],
        mode="markers", name=label, marker={"color": colour, "size": 9},
        error_x={"type": "data", "symmetric": False, "color": colour, "thickness": 2, "width": 0,
                 "array": [100 * (g["high"] - g["value"]) for g in got],
                 "arrayminus": [100 * (g["value"] - g["low"]) for g in got]},
        text=[results.FAULTS[k] for k in order],
        hovertemplate="%{text}<br>%{x:.0f}% caught<extra>" + label + "</extra>",
    ))  # fmt: skip
f.update_layout(hovermode="closest")
f.update_yaxes(tickvals=[len(order) - i for i in range(len(order))],
               ticktext=[results.FAULTS[k].replace(", ", ",<br>") for k in order],
               range=[0.4, len(order) + 0.6])  # fmt: skip
f.update_xaxes(range=[0, 104], ticksuffix="%", showgrid=True, gridcolor=ui.GRID)
ui.show(f, "Share of added faults that were caught, with 95% ranges")
st.caption(f"PM2.5 test on {metrics['made_on']}. Lines show 95% ranges.")
with st.expander("The same as a table"):
    st.markdown(results.summary_table(metrics))
real = results.load("realworld")["review"]
st.markdown(
    f"Of the {real['alerts']} strongest real alerts of 2026, one reviewer judged "
    f"{real['counts']['clear fault']} to be clear faults, {real['counts']['possible']} possible "
    f"and {real['counts']['looks real']} probably real readings. "
    f"[Full evaluation]({ui.REPO}/blob/main/reports/evaluation.md)"
)

st.header("Limits", anchor=False)
fa = seen["false_alarms"]["scaled"]["5%"]
st.markdown(f"""
- **A flag is a reason to look, not proof.** In the test, about {results.pct(fa["low"]["value"])} of
  ordinary moments were flagged as low and {results.pct(fa["high"]["value"])} as high.
- **A high reading may be real pollution nearby,** so it is never called more than "needs checking".
- **Nobody has marked which past readings were wrong,** so the true false alarm rate is unknown.
- **It needs neighbours.** Cities with fewer than five stations are not covered.
- **Readings can be weeks or months old.** The source is checked daily, but it publishes at
  irregular times. When its readings are over a week old, every page says so.
- When a station recovers from a long fault, its return to normal can be flagged too.
""")

st.header("Credits", anchor=False)
st.markdown(f"""
- **Readings:** Central Pollution Control Board (CPCB), collected by
  [Vonter/india-cpcb-aqi](https://github.com/Vonter/india-cpcb-aqi), under the
  [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/).
- **Station coordinates and US Embassy readings:** Patnaik, A. (2026), *India Air Quality Database*,
  XKDR Forum, [doi:10.5281/zenodo.24869180](https://doi.org/10.5281/zenodo.24869180), from CPCB and
  the US Department of State via AirNow, under
  [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
- **Map:** © OpenStreetMap contributors, © CARTO.

The processed data is shared under the ODbL 1.0 and the [code]({ui.REPO}) under the MIT licence.

Made by Salman Khursheed.
""")
