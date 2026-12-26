"""Shared pieces of the web app: data loading, status labels, chart style and small helpers."""

import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st

from aqwatch import store
from aqwatch.config import load_settings
from aqwatch.explain import CODES, explain

ACCENT, SECOND, CONTEXT = "#008573", "#C2571A", "#C3CACB"
INK, MUTED, GRID, SURFACE = "#1D2A2E", "#5D6B70", "#E3E7E6", "#FBFBF9"
FONT = "Source Sans, sans-serif"
NAMES = {"pm25": "PM2.5", "pm10": "PM10"}
OLD_DAYS = 7  # readings older than this get a notice
REPO = "https://github.com/Salman-Khursheed/air-quality-watchdog"
STATUSES = {  # most serious first: words, icon, badge colour, map colour, meaning
    "PROBABLY FAULTY": ("Probably faulty", ":material/error:", "red", "#C4362B",
                        "Stuck, impossible, or far too low for this station"),
    "NEEDS CHECKING": ("Needs checking", ":material/help:", "orange", "#E08A00",
                       "Unusual next to its neighbours. High readings may be real pollution"),
    "OK": ("OK", ":material/check_circle:", "green", "#2E9E5B", "Moves with its neighbours"),
    "OFFLINE": ("Offline", ":material/cloud_off:", "gray", "#5D6B70",
                "No valid reading for 12 hours or more"),
    "NOT ENOUGH DATA": ("Not enough data", ":material/hourglass_empty:", "gray", "#A9B3B5",
                        "Too new, or too few neighbours to compare with"),
}  # fmt: skip
CSS = """<style>
.block-container {max-width: 1120px; padding-top: 4.5rem;}
[data-testid="stMetricLabel"] p {color: #5D6B70;}
h1 {letter-spacing: -0.02em;}
@media (max-width: 640px) {.block-container {padding-left: 1rem; padding-right: 1rem;}}
</style>"""


# ---------------------------------------------------------------- data


@st.cache_resource
def _last_good() -> dict:
    return {}


@st.cache_resource(ttl=3600, show_spinner="Loading the latest readings")
def _published() -> store.AppData:
    data = store.load_published()
    _last_good()["data"] = data
    return data


@st.cache_resource(ttl=300, show_spinner=False)
def _fallback(problem: str) -> store.AppData:
    return _last_good().get("data") or store.load_sample(problem)


@st.cache_resource(ttl=300, show_spinner=False)
def _recent_failure() -> dict:
    """Remembers a failed download for five minutes, so that not every click waits for it."""
    return {}


def load() -> store.AppData:
    """The published files, or the bundled sample when they cannot be read."""
    failure = _recent_failure()
    if "problem" not in failure:
        try:
            return _published()
        except (requests.RequestException, OSError, ValueError, store.BadData) as e:
            failure["problem"] = type(e).__name__
    return _fallback(failure["problem"])


@st.cache_resource(ttl=3600, max_entries=1, show_spinner="Loading 210 days of readings")
def history(made_at: str, sample: bool) -> pd.DataFrame:
    """`made_at` makes sure a new release is read again."""
    return store.load_history(sample)


@st.cache_resource(ttl=3600, max_entries=6, show_spinner=False)
def city_history(made_at: str, sample: bool, ids: tuple[str, ...]) -> dict:
    h = history(made_at, sample)
    index = pd.date_range(h["ts"].min(), h["ts"].max(), freq="h", name="ts")
    return store.readings_of(h, list(ids), index)


# ---------------------------------------------------------------- page pieces


def when(value) -> str:
    t = pd.Timestamp(value)
    return f"{t.day} {t:%B %Y}"


def begin(title: str, lead: str) -> store.AppData:
    """Title, one line of explanation, date of the data and any notice. Returns the data."""
    st.html(CSS)
    data = load()
    st.title(title, anchor=False)
    st.markdown(lead)
    if data.problem:
        st.warning(
            "The latest files could not be loaded, so this is a small built-in sample of "
            f"{', '.join(sorted(data.stations['city'].unique()))} "
            f"with readings up to {when(data.status['data_up_to'])}. Please try again later.",
            icon=":material/cloud_off:",
        )
    if data.stations.empty or data.recent.empty:
        st.info("There are no readings to show at the moment. Please try again later.",
                icon=":material/hourglass_empty:")  # fmt: skip
        st.stop()
    end = pd.Timestamp(data.status["data_up_to"])
    age = (pd.Timestamp.now(tz=end.tz) - end).days
    if age > OLD_DAYS and not data.problem:
        st.info(
            f"These readings end on {when(end)} and are {age} days old. The source has not "
            "published newer readings. Everything here describes that date, not today.",
            icon=":material/history:",
        )
    return data


def badge(status: str) -> None:
    label, icon, colour, _, meaning = STATUSES[status]
    st.badge(label, icon=icon, color=colour, help=meaning)


def badge_text(status: str) -> str:
    label, icon, colour, *_ = STATUSES[status]
    return f":{colour}-badge[{icon} {label}]"


def pollutant_choice(key: str = "pollutant") -> str:
    return st.segmented_control("Pollutant", list(NAMES), format_func=NAMES.get, default="pm25",
                                key=key, required=True)  # fmt: skip


def labels(stations: pd.DataFrame) -> dict[str, str]:
    """Station id to its name without the city at the end."""
    out = {}
    for r in stations.itertuples():
        name = str(r.station_name).replace("_", " ").split(" - ")[0]
        out[r.station_id] = name.split(",")[0].strip() or r.station_id
    return out


def city_choice(data: store.AppData, wanted: str | None = None) -> str:
    cities = sorted(data.stations["city"].unique())
    start = cities.index(wanted) if wanted in cities else (
        cities.index("Delhi") if "Delhi" in cities else 0)  # fmt: skip
    return st.selectbox("City", cities, index=start)


def current_problems(data: store.AppData, pollutant: str) -> pd.DataFrame:
    """Open alerts behind the present status of each station, most serious first."""
    s = data.stations.set_index("station_id")[f"status_{pollutant}"]
    a = data.alerts[(data.alerts["pollutant"] == pollutant) & data.alerts["open"]]
    a = a.assign(now=a["station_id"].map(s))
    a = a[a["now"].isin(["PROBABLY FAULTY", "NEEDS CHECKING"]) & (a["code"] != "OFFLINE")]
    order = a["status"].map({"PROBABLY FAULTY": 0, "NEEDS CHECKING": 1})
    return a.assign(order=order).sort_values(["order", "severity"], ascending=[True, False])


def reason(alert) -> str:
    return f"**{CODES[alert['code']]}.** {explain(alert)}"


def station_link(station_id: str, label: str) -> None:
    st.page_link("app_pages/station.py", label=label, icon=":material/arrow_forward:",
                 query_params={"station": station_id})  # fmt: skip


def neighbours_needed() -> int:
    return load_settings()["method"]["min_neighbours"]


# ---------------------------------------------------------------- charts


def figure(height: int = 380, legend: bool = True) -> go.Figure:
    f = go.Figure()
    f.update_layout(
        height=height, margin={"l": 0, "r": 8, "t": 34 if legend else 8, "b": 0},
        paper_bgcolor=SURFACE, plot_bgcolor=SURFACE,
        font={"family": FONT, "color": INK, "size": 14},
        hovermode="x unified", dragmode=False, showlegend=legend,
        legend={"orientation": "h", "y": 1.0, "yanchor": "bottom", "x": 0, "font": {"size": 14}},
        hoverlabel={"bgcolor": "white", "bordercolor": GRID, "font": {"color": INK}},
    )  # fmt: skip
    f.update_xaxes(showgrid=False, tickfont={"color": MUTED}, linecolor=GRID, showline=True,
                   automargin=True)  # fmt: skip
    f.update_yaxes(gridcolor=GRID, zeroline=False, tickfont={"color": MUTED}, rangemode="tozero",
                   automargin=True)  # fmt: skip
    return f


def line(f: go.Figure, series: pd.Series, name: str, color: str, **style) -> None:
    hover = style.pop("hover", True)
    f.add_scatter(
        x=series.index, y=series.to_numpy(), name=name, mode="lines",
        line={"color": color, "width": style.pop("width", 2), **style},
        hovertemplate="%{y:.0f}" if hover else None, hoverinfo=None if hover else "skip",
        showlegend=bool(name),
    )  # fmt: skip


def shade(f: go.Figure, start, end, color: str = SECOND) -> None:
    f.add_vrect(x0=start, x1=end, fillcolor=color, opacity=0.1, line_width=0, layer="below")


def show(f: go.Figure, alt: str, key: str | None = None) -> None:
    st.plotly_chart(f, config={"displayModeBar": False, "scrollZoom": False}, theme=None, alt=alt,
                    key=key)  # fmt: skip
