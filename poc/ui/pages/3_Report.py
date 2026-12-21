import pandas as pd
import streamlit as st

from api_client import ApiError, call

st.set_page_config(page_title="Report", layout="wide")
st.title("Report and threshold calibration")

try:
    df = pd.DataFrame(call("GET", "/report", reviewer=True).json())
except ApiError as exc:
    st.error(str(exc))
    st.stop()

if df.empty:
    st.info("No sessions yet.")
    st.stop()

c1, c2, c3, c4 = st.columns(4)
c1.metric("Sessions", len(df))
c2.metric("Sent to review", int((df["automated_decision"] == "manual_review").sum()))
c3.metric("Retry", int((df["automated_decision"] == "retry").sum()))
c4.metric("Fields corrected after Copilot", int(df["corrected_field_count"].sum()))

st.dataframe(df, use_container_width=True, hide_index=True)
st.download_button("Download CSV", df.to_csv(index=False).encode("utf-8"), "verification_report.csv", "text/csv")


def rate(mask_num, mask_den) -> str:
    den = int(mask_den.sum())
    return "n/a" if den == 0 else f"{100 * int((mask_num & mask_den).sum()) / den:.1f}% ({int((mask_num & mask_den).sum())}/{den})"


st.subheader("Face match threshold")
st.caption("Uses sessions labelled genuine / impostor. FMR = impostors accepted, FNMR = genuine users rejected. "
           "Only meaningful with many labelled pairs. The score is the combined SFace + AuraFace score "
           "(0 = a typical stranger pair). Benchmark thresholds: 3.12 = 1 stranger in 1,000 gets through "
           "(the 'match' line), 2.20 = 1 in 100 (below it: 'no match').")
face = df.dropna(subset=["face_similarity"])
t = st.slider("Combined score threshold", -3.0, 10.0, 3.12, 0.01)
accepted = face["face_similarity"] >= t
c1, c2 = st.columns(2)
c1.metric("FMR (false match)", rate(accepted, face["test_label"] == "impostor"))
c2.metric("FNMR (false non-match)", rate(~accepted, face["test_label"] == "genuine"))

st.subheader("Liveness (PAD) threshold")
st.caption("APCER = attacks (print/screen) accepted as live, BPCER = genuine selfies rejected.")
pad = df.dropna(subset=["liveness_score"])
lt = st.slider("Live-score threshold", 0.0, 1.0, 0.5, 0.01)
live = pad["liveness_score"] >= lt
c1, c2 = st.columns(2)
c1.metric("APCER", rate(live, pad["test_label"].isin(["attack_print", "attack_screen"])))
c2.metric("BPCER", rate(~live, pad["test_label"] == "genuine"))
