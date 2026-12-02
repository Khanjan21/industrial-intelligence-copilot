"""Industrial Intelligence Copilot - entry point with two assistants in the sidebar.

Run:  .venv\\Scripts\\streamlit run app/streamlit_app.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import streamlit as st  # noqa: E402

from app import ui  # noqa: E402
from copilot import config as cfg  # noqa: E402

st.set_page_config(page_title=f"{cfg.COMPANY_NAME} · Industrial Copilot", page_icon="🏭", layout="wide")
ui.apply_style()   # compact fonts, small wrapping suggestion buttons

pages = [
    st.Page("views/plant_chat.py", title="Plant Copilot", icon="🏭", default=True),
    st.Page("views/medicines_chat.py", title="Medicines Inquiry", icon="💊"),
]
st.navigation(pages).run()
