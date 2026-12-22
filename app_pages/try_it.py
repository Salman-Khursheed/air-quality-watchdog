"""Try it: break a real station on purpose and watch the detector respond."""

import numpy as np
import pandas as pd
import streamlit as st

from aqwatch import ui
from aqwatch.config import load_settings
from aqwatch.demo import try_fault
from aqwatch.explain import explain

KINDS = {
    "low": "Reads too low",
    "high": "Reads too high",
    "drift": "Slowly drifts too low",
    "stuck": "Sticks on one value",
    "silent": "Goes silent",
}

data = ui.begin("Try it", "Break a real station on purpose and see if the detector notices.")
stations = data.stations.set_index("station_id")
names = ui.labels(data.stations)
settings = load_settings()

controls, result = st.columns([2, 5], gap="large")
with controls:
    pollutant = ui.pollutant_choice()
    status = stations[f"status_{pollutant}"]
    calm = sorted(stations.loc[status == "OK", "city"].unique())
    if not calm:
        st.markdown("No station is in good enough order to try this at the moment.")
        st.stop()
    city = st.selectbox("City", calm, index=calm.index("Delhi") if "Delhi" in calm else 0)
    ids = sorted(stations.index[(stations["city"] == city) & (status == "OK")], key=names.get)
    station = st.selectbox("Station (only those that are OK now)", ids, format_func=names.get)
    kind = st.selectbox("Fault", list(KINDS), format_func=KINDS.get)
    size = 0
    if kind in ("low", "drift"):
        size = st.slider("How much too low", 5, 90, 50, 5, format="%d%%") / 100
    elif kind == "high":
        size = st.slider("How much too high", 10, 300, 100, 10, format="%d%%") / 100
    days = st.slider("For how many days, up to the latest reading", 1, 30,
                     14 if kind == "drift" else 4)  # fmt: skip

ids = tuple(sorted(stations.index[stations["city"] == city]))
readings = ui.city_history(data.status["made_at"], bool(data.problem), ids)
trial = try_fault(readings, station, pollutant, kind, size, days * 24, settings)

with result:
    if trial.status == "OK":
        st.subheader("Not noticed", anchor=False)
        st.markdown(
            "The change is too small or too short to stand out from this station's ordinary ups "
            "and downs. Try a larger or longer fault."
        )
    else:
        after = f"{trial.hours} hours" if trial.hours < 72 else f"{trial.hours / 24:.0f} days"
        st.subheader(f"Noticed after {after}", anchor=False)
        ui.badge(trial.status)
        st.markdown(explain(trial.alert))
    if trial.already:
        st.caption("This station already had a small alert before the fault was added.")

    elif trial.code in ("LOW", "HIGH"):
        sign = -1 if trial.code == "LOW" else 1
        limit = settings["thresholds"][pollutant][f"{trial.code.lower()}_check"]
        if sign * trial.score_before > 0.75 * limit:
            st.caption(
                "This station was already close to the limit, so even a small fault tips it over."
            )

    first = trial.start - pd.Timedelta(days=max(7, days))
    f = ui.figure(380)
    ui.shade(f, trial.start, trial.after.index[-1])
    if kind != "silent":
        ui.line(f, trial.before.loc[trial.start :], "Real readings", ui.CONTEXT)
    ui.line(f, trial.expected.loc[first:], "Expected from neighbours", ui.SECOND, dash="dot")
    ui.line(f, trial.after.loc[first:], "With your fault", ui.ACCENT)
    seen = [s.loc[first:] for s in (trial.before, trial.after, trial.expected)]
    top = np.nanpercentile(np.concatenate(seen), 99.5)
    f.update_yaxes(range=[0, top * 1.15 if top > 0 else 1])
    ui.show(f, f"{ui.NAMES[pollutant]} at {names[station]} with an added fault")
    st.caption(f"Hourly {ui.NAMES[pollutant]} in µg/m³. Shaded: the days with your fault.")

    if kind in ("low", "high", "drift") and not np.isnan(trial.score):
        limits = settings["thresholds"][pollutant]
        low = trial.score < 0
        check = limits["low_check"] if low else limits["high_check"]
        strong = limits["low_faulty"] if low else limits["high_strong"]
        st.markdown(
            f"**How unusual the last three days look: {abs(trial.score):.1f}** on the "
            f"{'low' if low else 'high'} side. Above {check:.1f} a station needs checking"
            + (f", and above {strong:.1f} it is probably faulty." if low else
               ". High readings never count as probably faulty, because they may be real.")
            + (" It passed that limit earlier, and an alert keeps its most serious status."
               if trial.status == "PROBABLY FAULTY" and low and -trial.score < strong else "")
        )  # fmt: skip
