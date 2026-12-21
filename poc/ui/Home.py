import streamlit as st

from api_client import API_URL, call

st.set_page_config(page_title="Verification POC", layout="wide")
st.title("Identity verification POC")
st.caption("Internal testing only. Use synthetic or consented test images. Nothing here is approved automatically.")

try:
    health = call("GET", "/health").json()
    c1, c2, c3 = st.columns(3)
    c1.metric("API", "online")
    c2.metric("Face models", "ready" if health["face_models"] else "missing")
    c3.metric("Liveness model", "ready" if health["liveness_model"] else "missing")
    if not health["face_models"]:
        st.warning("Face models are missing: run `python scripts/download_models.py models` in poc/api (see README).")
    if not health["liveness_model"]:
        st.info("No liveness (PAD) model configured: liveness shows as 'not available'. See README to add one.")
except Exception as exc:  # noqa: BLE001
    st.error(f"Cannot reach the API at {API_URL}: {exc}")

st.markdown(
    """
**Pages**
1. **New verification**: upload a Saudi ID or passport + a selfie, paste Copilot's JSON or type the fields, run the checks.
2. **Review queue**: see the evidence and check results, decide verified / rejected / retry, delete evidence.
3. **Report**: export results and try face/liveness thresholds against labelled test sessions.
"""
)
