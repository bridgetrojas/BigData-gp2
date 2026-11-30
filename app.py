"""
SafeStay web app (Task 5).  Run:  streamlit run app.py
Owner: Zina Assali (D)

Pages: Chat (st.chat_input, history in st.session_state, New conversation button)
       Map  (month + budget -> st.map of hotels and attractions, top 10 places, top 5 neighbourhoods)
Every answer shows its sources and the age of hotel prices. Map credits OpenStreetMap contributors.
"""
import streamlit as st

st.set_page_config(page_title="SafeStay - San Francisco")
st.title("SafeStay - San Francisco")
st.info("Scaffold only. Pages are built in Task 5.")
