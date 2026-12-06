"""
SafeStay web app (Task 5).  Run:  streamlit run app.py
Owner: Zina Assali (D)

Pages: Chat (st.chat_input, history in st.session_state, New conversation button)
       Map  (month + budget -> st.map of hotels and attractions, top 10 places, top 5 neighbourhoods)
Every answer shows its sources and the age of hotel prices. Map credits OpenStreetMap contributors.

All the logic lives in tasks/t5_assistant.py; this file only draws the pages.
Streamlit reruns this whole script on every click, so:
  * the conversation and the details collected so far live in st.session_state
  * slow loads are wrapped in st.cache_data, and every API response is cached on disk (common/cache.py)
API keys are read from environment variables only and are never shown on screen.
"""
import calendar
import os
from datetime import date

import pandas as pd
import streamlit as st

from common import cache, config
from tasks import t5_assistant as t5

st.set_page_config(page_title="SafeStay - San Francisco", page_icon="\U0001F3E8", layout="wide")

MONTHS = list(calendar.month_name)[1:]
HOTEL_COLOUR, PLACE_COLOUR = "#1f6fd1", "#e0442f"
OSM_CREDIT = "Map data and attractions © OpenStreetMap contributors (ODbL)."


def md(text):
    """Streamlit treats $...$ as LaTeX, which breaks '$150 ... $200'. Escape dollar signs."""
    return str(text).replace("$", "\\$")


# ----------------------------------------------------------------------------- session state

def new_conversation():
    st.session_state.messages = []
    st.session_state.conv_state = t5.empty_state()
    st.session_state.saved_len = None


if "messages" not in st.session_state:
    new_conversation()


# ----------------------------------------------------------------------------- sidebar

with st.sidebar:
    st.header("SafeStay")
    st.caption(f"Trip planner for {config.CITY}, built on open city data.")
    st.button("New conversation", on_click=new_conversation, type="primary", width="stretch")

    st.subheader("Details collected so far")
    req = st.session_state.conv_state["request"]
    shown = {
        "City": config.CITY,
        "Check-in": req.get("check_in") or "-",
        "Nights": req.get("nights") or "-",
        "Guests": req.get("guests") or "-",
        "Budget / night": f"${req['max_price_per_night']:,.0f}" if req.get("max_price_per_night") else "-",
        "Month": calendar.month_name[req["month"]] if req.get("month") else "-",
        "Preferences": ", ".join(req.get("preferences") or []) or "-",
    }
    st.dataframe(pd.DataFrame({"Field": shown.keys(), "Value": [str(v) for v in shown.values()]}),
                 hide_index=True, width="stretch")

    st.subheader("Data mode")
    live = st.toggle("Live hotel prices", value=False,
                     help="On: call Xotelo now. Off: reuse cached prices (labelled with their age).")
    os.environ["SAFESTAY_FORCE_LIVE"] = "xotelo" if live else ""
    offline = st.toggle("Offline (cache only)", value=False,
                        help="Use only saved API responses, e.g. if the Wi-Fi or a service is down.")
    os.environ["SAFESTAY_OFFLINE"] = "1" if offline else "0"

    st.subheader("Transcript")
    t_title = st.text_input("Title", placeholder="e.g. missing budget")
    # Disabled once this conversation is saved, so one click cannot append it twice.
    already = st.session_state.get("saved_len") == len(st.session_state.messages)
    if st.button("Save transcript", width="stretch",
                 disabled=not st.session_state.messages or already):
        path = t5.save_transcript(st.session_state.messages, t_title or None)
        st.session_state.saved_len = len(st.session_state.messages)
        st.toast(f"Saved to {path.relative_to(config.ROOT)}")
        st.rerun()
    if already and st.session_state.messages:
        st.caption("This conversation is saved in output/t5_transcripts.md.")

    if not config.has("GROQ_API_KEY"):
        st.warning("GROQ_API_KEY is not set. Copy .env.example to .env and add your key, "
                   "then restart the app.")


st.title("SafeStay - San Francisco")
chat_tab, map_tab = st.tabs(["\U0001F4AC Chat", "\U0001F5FA️ Map"])


# ----------------------------------------------------------------------------- chat page

def show_message(m):
    with st.chat_message(m["role"]):
        st.markdown(md(m["content"]))
        for title, df in m.get("tables", []):
            st.caption(md(title))
            st.dataframe(df, hide_index=True, width="stretch")
        if m.get("sources"):
            st.caption("**Sources:** " + md(" • ".join(m["sources"])))


with chat_tab:
    if not st.session_state.messages:
        st.markdown(md("Ask about a stay in San Francisco, for example: *\"Cheapest hotel for two "
                       "nights from 12 March, two adults, under $150 a night\"* or *\"What are the best "
                       "places to visit in July?\"*"))
    for m in st.session_state.messages:
        show_message(m)

    prompt = st.chat_input("Ask SafeStay about your San Francisco trip")
    if prompt:
        user_msg = {"role": "user", "content": prompt}
        st.session_state.messages.append(user_msg)
        show_message(user_msg)
        with st.spinner("Working on it... (a hotel search for new dates fetches live prices "
                        "and can take about a minute the first time)"):
            out = t5.respond(prompt, st.session_state.conv_state)
        st.session_state.conv_state = out["state"]
        reply = {"role": "assistant", "content": out["text"], "kind": out["kind"],
                 "tables": out.get("tables", []), "sources": out.get("sources", []),
                 "table_previews": [(t, t5.table_preview(df)) for t, df in out.get("tables", [])]}
        st.session_state.messages.append(reply)
        st.rerun()


# ----------------------------------------------------------------------------- map page

@st.cache_data(show_spinner=False)
def load_task4_hotels(mtime):
    """Task 4 hotels (output/t4_hotels.csv). mtime makes the cache refresh when the file changes."""
    return pd.read_csv(config.OUTPUT_DIR / "t4_hotels.csv")


@st.cache_data(show_spinner=False)
def load_places(month, budget):
    return t5.get_places(month, budget)


def latlon(df):
    lat = t5._col(df, "lat", "latitude")
    lon = t5._col(df, "lon", "lng", "longitude")
    if lat is None or lon is None:
        raise KeyError("no latitude/longitude columns")
    return df.rename(columns={lat: "lat", lon: "lon"})


with map_tab:
    c1, c2 = st.columns(2)
    month_name = c1.selectbox("Month", MONTHS, index=date.today().month % 12)
    budget = c2.number_input("Nightly budget (USD)", min_value=20, max_value=2000, value=200, step=10)
    month = MONTHS.index(month_name) + 1

    layers, notes = [], []
    hotels_path = config.OUTPUT_DIR / "t4_hotels.csv"
    try:
        hotels = latlon(load_task4_hotels(hotels_path.stat().st_mtime))
        price = t5._price_col(hotels)
        if price is not None:
            hotels = hotels[hotels[price] <= budget]
        layers.append(hotels[["lat", "lon"]].assign(color=HOTEL_COLOUR, size=35))
        when = t5._col(hotels, "retrieved_at")
        if when is not None and len(hotels):
            notes.append("Hotel prices: Xotelo, "
                         + cache.describe({"source": "cache", "retrieved_at": hotels[when].min()}))
    except Exception as exc:
        hotels = None
        st.warning(f"Task 4 hotels are not available yet ({type(exc).__name__}).")

    attractions = hoods = None
    try:
        with st.spinner("Ranking places and neighbourhoods..."):
            attractions, hoods, _ = load_places(month, float(budget))
        layers.append(latlon(attractions)[["lat", "lon"]].assign(color=PLACE_COLOUR, size=60))
    except Exception as exc:
        st.warning(f"Task 8 places are not available yet ({type(exc).__name__}: {str(exc)[:100]}).")

    if layers:
        st.map(pd.concat(layers, ignore_index=True), latitude="lat", longitude="lon",
               color="color", size="size")
    st.markdown(f":blue[●] Hotels within \\${budget:,} per night "
                f"({0 if hotels is None else len(hotels)})     :red[●] Attractions")

    if attractions is not None:
        st.subheader(f"Top 10 places to visit in {month_name}")
        st.dataframe(attractions.head(10), hide_index=True, width="stretch")
    if hoods is not None:
        st.subheader(f"Top 5 neighbourhoods in {month_name}")
        st.dataframe(hoods.head(5), hide_index=True, width="stretch")

    st.caption("**Sources:** " + md(" • ".join(
        notes + [t5.SOURCE_OSM, t5.SOURCE_INCIDENTS, "Hotels: Task 4 (output/t4_hotels.csv)."])))
    st.caption(OSM_CREDIT)
