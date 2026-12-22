"""Entry point of the web app: streamlit run streamlit_app.py"""

import streamlit as st

st.set_page_config(page_title="Air Quality Sensor Watchdog", page_icon=":material/sensors:",
                   layout="wide")  # fmt: skip
st.navigation(
    [
        st.Page("app_pages/overview.py", title="Overview", icon=":material/map:", default=True),
        st.Page("app_pages/station.py", title="Station", icon=":material/sensors:"),
        st.Page("app_pages/city.py", title="City", icon=":material/location_city:"),
        st.Page("app_pages/try_it.py", title="Try it", icon=":material/science:"),
        st.Page("app_pages/about.py", title="About", icon=":material/info:"),
    ],
    position="top",
).run()
